"""Clips a person chose themselves: a range of a video (whole or in parts), several picked stretches, and the cutting board."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ..config import Config
from ..core import progress
from ..core.sources import Source
from ..core.work import clip_dir, clip_id, done, free_gb, read_json, write_json
from ..finding.moments import format_time
from ..streams.fetch import fetch_meta, fetch_range, probe
from .common import MIN_FREE_GB, PipelineError, open_work
from .drafts import stage_fetch, stage_render, stage_transcribe
from .text import stage_write

log = logging.getLogger("clipper.pipeline")  # one name in the log for every stage, as before the stages had files of their own


MAX_PART_S = 300.0  # a single clip longer than five minutes is not a short any more; split it into parts instead
MIN_PART_S = 8.0


def parse_clock(text) -> float:
    """Seconds from "1:02:30", "2:30", "150" or 150."""
    if isinstance(text, (int, float)):
        return float(text)
    parts = str(text).strip().split(":")
    if not parts or len(parts) > 3 or any(not p.strip() for p in parts):
        raise ValueError(f"{text!r} is not a time; write it as hours:minutes:seconds, minutes:seconds or seconds")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise ValueError(f"{text!r} is not a time; write it as hours:minutes:seconds, minutes:seconds or seconds") from None
    if any(n < 0 for n in nums):
        raise ValueError("a time cannot be negative")
    return sum(n * 60 ** i for i, n in enumerate(reversed(nums)))


def split_range(start_s: float, end_s: float, parts: int = 1, part_s: float | None = None) -> list[tuple[float, float]]:
    """The (start, end) of each part of a range: ``parts`` equal parts, or parts of ``part_s`` seconds each.

    With ``part_s`` a short leftover at the end is added to the last part, so no part is a few seconds long.
    """
    total = end_s - start_s
    if total <= 0:
        raise ValueError("the end must be after the start")
    if part_s:
        if part_s < MIN_PART_S:
            raise ValueError(f"each part must be at least {MIN_PART_S:g} seconds")
        count = max(1, int(total // part_s))
        edges = [start_s + i * part_s for i in range(count)] + [end_s]
        if total - count * part_s >= MIN_PART_S:  # enough left over for a part of its own
            edges = [start_s + i * part_s for i in range(count + 1)] + [end_s]
    else:
        if parts < 1:
            raise ValueError("the number of parts must be at least 1")
        edges = [start_s + total * i / parts for i in range(parts + 1)]
    segments = [(round(a, 2), round(b, 2)) for a, b in zip(edges, edges[1:])]
    longest = max(b - a for a, b in segments)
    if longest > MAX_PART_S:
        raise ValueError(f"a part would be {longest:.0f} seconds long; split it into more parts (at most {MAX_PART_S:.0f} seconds each)")
    if min(b - a for a, b in segments) < MIN_PART_S:
        raise ValueError(f"a part would be shorter than {MIN_PART_S:g} seconds; use fewer parts")
    return segments


def fresh_meta(source: Source, work: Path, cfg: Config) -> dict:
    """The video's details. Ones saved while it was still live carry the length it had then, so they are asked for again."""
    if (read_json(work / "meta.json", {}) or {}).get("is_live"):
        (work / "meta.json").unlink(missing_ok=True)
    return fetch_meta(source, work, cfg)


def stage_cut(url: str, cfg: Config, start_s: float = 0.0, end_s: float | None = None, parts: int = 1, part_s: float | None = None,
              part_label: bool = True) -> list[Path]:
    """Make draft clips from a range a person chose in a video (a link or a file), whole or split into numbered parts.

    No chat is needed and nothing is searched for: the range is the clip. Each part gets its own draft.
    """
    source, work = open_work(url, cfg)
    meta = fresh_meta(source, work, cfg)
    start_s, end_s = _chosen_range(meta, float(start_s), end_s)
    segments = split_range(start_s, end_s, parts, part_s)
    return _make_own(url, cfg, _own_drafts(source, work, meta, segments, part_label))


def stage_cut_list(url: str, cfg: Config, ranges) -> list[Path]:
    """Make a draft from each of several stretches a person picked in one video (from its transcript, or from a
    chatbot's suggestions). Each is a clip of its own: no "Part 1, Part 2" labels."""
    source, work = open_work(url, cfg)
    meta = fresh_meta(source, work, cfg)
    length = float(meta.get("duration_s") or 0)
    picked: list[tuple[float, float]] = []
    for item in ranges or []:
        try:
            a, b = round(float(item[0]), 2), round(float(item[1]), 2)
        except (TypeError, ValueError, IndexError):
            raise ValueError("each stretch needs a start and an end in seconds") from None
        if not MIN_PART_S - 0.05 <= b - a <= MAX_PART_S + 0.05:
            raise ValueError(f"the stretch {format_time(a)} to {format_time(b)} is {b - a:.0f} seconds long; a clip is {MIN_PART_S:g} to {MAX_PART_S:.0f} seconds")
        if a < 0 or (length and b > length + 1):
            raise ValueError(f"the stretch {format_time(a)} to {format_time(b)} is outside the video ({format_time(length)} long)")
        picked.append((a, min(b, length) if length else b))
    if not picked:
        raise ValueError("no stretch was chosen, so there is nothing to make")
    picked.sort()
    if any(n[0] < p[1] - 0.01 for p, n in zip(picked, picked[1:])):
        raise ValueError("two of the chosen stretches overlap")
    ids: list[str] = []
    for one in picked:  # one at a time, so none is numbered as a part of the others
        ids += _own_drafts(source, work, meta, [one], False)
    return _make_own(url, cfg, ids)


def range_id(start_s: float, end_s: float) -> str:
    return f"{clip_id(start_s)}-{clip_id(end_s)}"


def _chosen_range(meta: dict, start_s: float, end_s: float | None) -> tuple[float, float]:
    length = float(meta.get("duration_s") or 0)
    if end_s is None:
        if not length:
            raise PipelineError("this video's length is not known, so give an end time")
        end_s = length
    if length and end_s > length + 1:
        raise PipelineError(f"the end ({format_time(end_s)}) is after the end of the video ({format_time(length)})")
    end_s = min(float(end_s), length) if length else float(end_s)
    if end_s <= start_s:
        raise PipelineError("the end must be after the start")
    return float(start_s), end_s


def stage_range(url: str, cfg: Config, start_s: float = 0.0, end_s: float | None = None) -> Path:
    """Download one chosen part of a video once, for the cutting board, where a person marks the cuts on a timeline.

    Only this part is downloaded, never the whole video, and at most ``fetch.max_range_minutes`` of it.
    """
    source, work = open_work(url, cfg)
    meta = fresh_meta(source, work, cfg)
    a, b = _chosen_range(meta, start_s, end_s)
    if b - a < MIN_PART_S:
        raise PipelineError(f"this part is {b - a:.0f} seconds long; a clip needs at least {MIN_PART_S:g} seconds")
    most = cfg.fetch.max_range_minutes * 60
    if b - a > most + 1:
        raise PipelineError(
            f"this part is {format_time(b - a)} long; the cutting board takes at most {cfg.fetch.max_range_minutes:g} minutes at a time "
            "(fetch.max_range_minutes in config.yaml). Choose a shorter part, or do it in two goes."
        )
    d = work / "ranges" / range_id(a, b)
    d.mkdir(parents=True, exist_ok=True)
    out, note = d / "range.mp4", d / "range.json"
    info = read_json(note, {})
    if not done(out) or info.get("range") != [a, b]:
        if free_gb(cfg.data_dir) < MIN_FREE_GB:
            raise PipelineError(f"less than {MIN_FREE_GB:.0f} GB free on {cfg.data_dir.anchor}; delete old work folders before fetching more")
        for f in d.iterdir():
            if f.is_file():
                f.unlink()
        progress.stage("download", f"{format_time(b - a)} of video")
        log.info("downloading %s to %s of %s (%s) for the cutting board", format_time(a), format_time(b), meta.get("title") or source.url, format_time(b - a))
        t0 = time.monotonic()
        fetch_range(source, a, b, out, cfg)
        log.info("downloaded in %.0fs (%.0f MB)", time.monotonic() - t0, out.stat().st_size / 1e6)
    pr = probe(out, cfg)
    write_json(note, {
        "id": d.name, "range": [a, b], "start_s": a, "end_s": b, "duration_s": round(pr["duration_s"], 2), "width": pr["width"], "height": pr["height"],
        "url": source.url, "platform": source.platform, "title": meta.get("title", ""), "channel": meta.get("channel", ""), "ready": True,
    })
    log.info("ready on the cutting board: %s", d.name)
    return out


def check_segments(segments, length: float) -> list[tuple[float, float]]:
    """The pieces marked on the cutting board (seconds from the start of the downloaded part), checked and in order."""
    out: list[tuple[float, float]] = []
    for seg in segments or []:
        try:
            a, b = round(float(seg[0]), 2), round(float(seg[1]), 2)
        except (TypeError, ValueError, IndexError):
            raise ValueError("each piece needs a start and an end in seconds") from None
        if not (0 <= a < b <= length + 0.5):
            raise ValueError(f"a piece ({a:g} to {b:g} seconds) is outside the downloaded part ({length:g} seconds long)")
        if b - a < MIN_PART_S - 0.05:
            raise ValueError(f"piece {len(out) + 1} is {b - a:.1f} seconds long; a clip needs at least {MIN_PART_S:g} seconds. Move or remove a cut.")
        if b - a > MAX_PART_S + 0.05:
            raise ValueError(f"piece {len(out) + 1} is {b - a:.0f} seconds long; a clip can be at most {MAX_PART_S:.0f} seconds. Add a cut inside it.")
        out.append((a, min(b, length)))
    if not out:
        raise ValueError("no pieces are chosen, so there is nothing to make")
    out.sort()
    if any(n[0] < p[1] - 0.01 for p, n in zip(out, out[1:])):
        raise ValueError("two pieces overlap")
    return out


def stage_cut_range(url: str, cfg: Config, rid: str, segments, part_label: bool = True) -> list[Path]:
    """Make draft clips from the pieces marked on the cutting board, cut out of the part that is already downloaded."""
    source, work = open_work(url, cfg)
    d = work / "ranges" / rid
    info = read_json(d / "range.json", {})
    if not info.get("ready") or not done(d / "range.mp4"):
        raise PipelineError(f"the downloaded part {rid} is not there any more; download it again under New clips, Pick the part myself")
    meta = fresh_meta(source, work, cfg)
    base = float(info["start_s"])
    pieces = [(round(base + a, 2), round(base + b, 2)) for a, b in check_segments(segments, float(info["duration_s"]))]
    return _make_own(url, cfg, _own_drafts(source, work, meta, pieces, part_label, {"range_id": rid}))


def _touched(state: dict) -> bool:
    """Whether a person has done something with this clip that making another piece must not undo."""
    return bool(state.get("status") in ("approved", "rejected", "deleted") or state.get("held") or state.get("exported") or state.get("exports")
                or state.get("status_log") or state.get("copy_source") == "edited" or state.get("deleted_at"))


def _own_drafts(source: Source, work: Path, meta: dict, segments: list[tuple[float, float]], part_label: bool, extra: dict | None = None) -> list[str]:
    """Write the clip.json of each piece a person chose. Returns the clip ids, in order."""
    ids: list[str] = []
    for n, (a, b) in enumerate(segments, 1):
        # The folder is named after the second the piece starts at. When a clip is already there, the new piece only takes
        # its place if that clip is this very piece asked for again, or a draft of your own that nobody has touched yet.
        # A clip the program found there, and one you approved, rejected, edited, put aside, binned or made videos of, is
        # kept, and the new piece gets a folder of its own beside it. (Until 2026-12-02 an approved, finished clip was
        # wiped without a word by a new piece that started at the same second.)
        kept = []
        for name in (clip_id(a), clip_id(a) + "x", *(f"{clip_id(a)}x{i}" for i in range(2, 100))):
            d = clip_dir(work, name)
            state = read_json(d / "clip.json", {}) if (d / "clip.json").exists() else {}
            if (d / "clip.json").exists() and not state:
                kept.append(name)  # there, but it cannot be read this moment: never treated as empty and written over
                continue
            if not state or state.get("source_range") == [a, b]:
                break
            if state.get("trigger") == "manual" and state.get("source_range") and not _touched(state):
                break
            kept.append(name)
        else:
            raise PipelineError(f"too many clips already start at {format_time(a)} of this video. Delete some of them on My clips, then try again.")
        if kept and not state:
            log.info("a clip that starts at the same second is kept (%s); the new piece is made beside it as %s", ", ".join(kept), d.name)
        before_range = state.get("source_range")
        if state.get("source_range") != [a, b]:  # another range under the same name: its old files do not belong to it
            for f in d.iterdir() if d.exists() else []:
                if f.is_file() and f.name != "clip.json":
                    try:
                        f.unlink()
                    except PermissionError:
                        raise PipelineError(f"an older clip that starts at the same second ({d.name}) is in use: its file {f.name} is open, "
                                            "probably playing on the review page. Pause it or reload the page, then try again.") from None
            state = {}  # a different clip: it has not been reviewed, whatever the old one was
        reopen = False
        if state.get("status") == "deleted":
            # Deleted, then asked for again by a person: it comes back for review instead of being skipped without a word.
            state.pop("status")
            state.pop("exported", None)
            reopen = True
        elif state.get("status") == "rejected":
            # A rejection is a decision about this very stretch: it stays, and the log says why nothing is made.
            log.warning("clip %s (%s to %s) was rejected before, so it is left rejected. Press \"Back to review\" on it in the Rejected list if you want it again.",
                        d.name, format_time(a), format_time(b))
        # The very same piece asked for again: a trim the person made on it since is kept (its video is cut that way).
        trim = {} if reopen else {k: state[k] for k in ("cut_start_s", "cut_end_s", "cut_auto") if k in state}
        state.update({
            "id": d.name, "rank": n, "score": 0, "activity": 0, "messages": 0, "trigger": "manual", "signals": {},
            "peak_s": a, "start_s": a, "end_s": b, "cut_start_s": a, "cut_end_s": b, "cut_auto": False, "source_range": [a, b],
            "part": n if len(segments) > 1 else None, "parts": len(segments) if len(segments) > 1 else None, "part_label": bool(part_label),
            "vod_url": source.url, "platform": source.platform, "channel": meta.get("channel", ""),
            "channel_handle": meta.get("channel_id", "") if source.platform in ("youtube", "kick") else "",
            "source_url": meta.get("channel_url") or source.url, "stream_title": meta.get("title", ""),
            "range_id": None, **(extra or {}),
        })
        state.update(trim)
        state.setdefault("status", "candidate")
        state.setdefault("made_at", time.strftime("%Y-%m-%d %H:%M:%S"))
        write_json(d / "clip.json", state, reopen=reopen or state.get("source_range") != before_range)
        ids.append(d.name)
    log.info("%d clip(s) to make from %s to %s of %s", len(ids), format_time(segments[0][0]), format_time(segments[-1][1]), meta.get("title") or source.url)
    return ids


def stage_redo(cfg: Config, keys: list[str]) -> list[Path]:
    """Make again the drafts of clips that could not be made: download, captions, text, draft video.

    ``keys`` are "<video folder>/<clip>". For a clip whose download failed (the internet dropped, or Twitch refused the
    download tool, as it did for every recording from 1 December 2026 until the tool was renewed) the moment is still on the
    site for days, so nothing is lost: the same piece is fetched again. A clip that still cannot be made keeps its reason.
    """
    from ..core.work import update_clip

    by_video: dict[str, list[str]] = {}
    for key in keys:
        video, _, clip = str(key).partition("/")
        if video and clip:
            by_video.setdefault(video, []).append(clip)
    made: list[Path] = []
    for video, ids in by_video.items():
        folder = cfg.data_dir / "work" / video
        states = {cid: read_json(folder / "clips" / cid / "clip.json", {}) for cid in ids}
        ids = [cid for cid in ids if states[cid] and states[cid].get("status") not in ("rejected", "deleted")]
        url = next((s.get("vod_url") for s in states.values() if s.get("vod_url")), None)
        if not ids:
            continue
        if not url:
            log.error("%s: these clips do not say which video they come from, so they cannot be made again: %s", video, ", ".join(ids))
            continue
        for cid in ids:
            update_clip(folder / "clips" / cid / "clip.json", {}, drop=("error",))  # the old reason goes; a new failure writes its own
        log.info("%s: trying %d clip(s) again: %s", video, len(ids), ", ".join(ids))
        made += _make_own(url, cfg, ids)
    return made


def _make_own(url: str, cfg: Config, ids: list[str]) -> list[Path]:
    failed: list[str] = []
    stage_fetch(url, cfg, only=ids, failed=failed)
    stage_transcribe(url, cfg, only=ids, failed=failed)
    stage_write(cfg, url, only=ids)
    made = stage_render(url, cfg, only=ids, failed=failed)
    if failed:
        log.warning("%d draft(s) made; %d could not be made and show their reason on the review page: %s", len(made), len(set(failed)), ", ".join(sorted(set(failed))))
    return made
