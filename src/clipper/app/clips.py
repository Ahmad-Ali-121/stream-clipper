"""What the review page shows: each clip as the page draws it, the clips in their order, and the parts on the cutting board."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ..core.work import clip_dirs, read_json, write_json
from .bin import in_bin

log = logging.getLogger("clipper.app.review")  # the name these lines have always had in the log


def videos_made(d: Path, state: dict) -> bool:
    """True when an approved clip's videos exist as it stands now: made, not edited since, explainer included if ticked."""
    if state.get("status") != "approved" or not state.get("exported") or not (d / "final.mp4").exists():
        return False
    if state.get("made_all") is False:  # the making was stopped or failed part-way through this clip: it is not finished
        return False
    exports = state.get("exports")
    if isinstance(exports, dict):  # a version ticked after the videos were made is still to be made
        if (state.get("simple", True) and "a" not in exports) or (state.get("explainer") and "xa" not in exports):
            return False
        # "Make a version B too" was ticked on this clip after its videos were made
        if state.get("ab") is True and ((state.get("simple", True) and "b" not in exports) or (state.get("explainer") and "xb" not in exports)):
            return False
        # version B was made and its render was taken away since (its opening text was changed): it is to be made again
        if (state.get("simple", True) and "b" in exports and not (d / "final_b.mp4").exists()) or \
                (state.get("explainer") and "xb" in exports and not (d / "explained_b.mp4").exists()):
            return False
    return not state.get("explainer") or (d / "explained.mp4").exists()


def _made_at(d: Path, state: dict) -> float:
    """When this clip was first made, as seconds since 1970. Older clips did not record it: their first file's time is used."""
    import time as _time

    for key in ("made_at", "found_at"):
        try:
            return _time.mktime(_time.strptime(str(state.get(key)), "%Y-%m-%d %H:%M:%S"))
        except (ValueError, TypeError, OverflowError):
            continue
    try:
        return min(f.stat().st_ctime for f in d.iterdir() if f.is_file())
    except (OSError, ValueError):
        return 0.0


def _framing(state: dict, cfg) -> dict | None:
    if cfg is None:
        return None
    from ..video.render import framing

    try:
        return framing(state, cfg)
    except Exception as e:  # a clip with odd numbers still shows; only its box editor is missing
        log.warning("clip %s: its framing could not be worked out: %s", state.get("id"), e)
        return None


def clip_view(d: Path, weights: dict | None = None, brief=None, cfg=None) -> dict:
    """What the page needs to draw one clip."""
    from ..finding import scoring
    from ..video.thumbs import cover_info

    c = read_json(d / "clip.json")
    video = "final.mp4" if (d / "final.mp4").exists() else ("source.mp4" if (d / "source.mp4").exists() else "")
    out = {k: c.get(k) for k in (
        "channel", "start_s", "end_s", "cut_start_s", "cut_end_s", "trigger", "score", "activity", "layout", "layout_reason",
        "transcript", "hook", "hook_b", "intro", "intro_b", "title", "title_b", "description", "tags", "explainer", "disclosure",
        "ai_keep", "ai_reason", "ai_rating", "error", "notes", "stream_title", "copy_source", "copy_problem", "ai_pick", "part", "parts",
    )}
    out.update(
        key=f"{d.parent.parent.name}/{c['id']}",  # work folder / clip id: unique across streams
        status=c.get("status", "candidate"), video=video, points=scoring.combined(c, weights), made=videos_made(d, c),
        videos=[n for n in ("final.mp4", "final_b.mp4", "explained.mp4", "explained_b.mp4", "source.mp4") if (d / n).exists()],
        fetch_start_s=c.get("fetch_start_s", 0), has_words=(d / "words.json").exists(),
        exported_name=Path(c["exported"]).name if c.get("exported") else "",
        cover=cover_info(d, c),
        simple=bool(c.get("simple", True)), held=bool(c.get("held")) and c.get("status", "candidate") == "candidate",
        # the finished files of this clip that are still in the ready folder, so they can be found by name
        files=[Path(p).name for p in (c.get("exports") or {"a": c.get("exported")}).values() if p and Path(p).exists()],
        made_at=_made_at(d, c), decided_at=c.get("decided_at") or "", platform=c.get("platform") or "", live=bool(c.get("live")),
        framing=_framing(c, cfg), said=float((c.get("signals") or {}).get("said") or 0), words_from=c.get("words_from") or "",
        campaign=brief.name if brief else "", campaign_issues=_campaign_issues(c, brief), ai_judged=bool(c.get("copy_at")), exported=bool(c.get("exported")),
        lo=c.get("fetch_start_s", c["start_s"]), hi=c.get("fetch_end_s", c["end_s"]),
        # two choices that belong to the clip: whether it comes out as A and B, and what its thumbnail must leave out
        ab=bool((cfg.render.ab_versions if cfg is not None else True) if c.get("ab") is None else c.get("ab")),
        cover_avoid=str(c.get("cover_avoid") or ""),
        binned=c.get("status") == "deleted",
        bin_days_left=(max(0, int(round((cfg.cleanup.bin_days if cfg is not None else 7) - (time.time() - float(c.get("deleted_at") or 0)) / 86400)))
                       if c.get("status") == "deleted" else None),
        # Changes whenever the clip's data or its draft video changes, so the page knows to redraw it.
        mtime=int(max((d / n).stat().st_mtime for n in ("clip.json", video) if n) * 1000),
    )
    return out


def _campaign_issues(state: dict, brief) -> list[dict]:
    if brief is None:
        return []
    from ..posting.post import campaign_check

    try:
        return campaign_check(state, brief)
    except Exception as e:  # a clip the check cannot read still shows up, with the reason
        return [{"level": "fail", "message": f"the campaign check could not run on this clip: {e}"}]


def current_brief(cfg):
    """The campaign chosen on the page, loaded; None when there is none or its file is broken (the page shows that)."""
    if cfg is None or not cfg.render.campaign:
        return None
    from ..posting.brief import load_brief
    from ..config import PROJECT_ROOT

    try:
        return load_brief(PROJECT_ROOT / "briefs" / f"{cfg.render.campaign}.yaml")
    except Exception as e:
        log.warning("the chosen campaign %r could not be loaded: %s", cfg.render.campaign, e)
        return None


def list_ranges(cfg) -> list[dict]:
    """The downloaded parts waiting on the cutting board, newest first."""
    out = []
    for note in (cfg.data_dir / "work").glob("*/ranges/*/range.json"):
        info = read_json(note, {})
        video = note.with_name("range.mp4")
        if not info.get("ready") or not video.exists():
            continue
        work = note.parent.parent.parent
        if not info.get("duration_s") or info.get("id") != note.parent.name:
            continue  # damaged notes: not offered (the folder can be deleted by hand)
        made = sum(1 for c in clip_dirs(work) if (s := read_json(c / "clip.json", {})).get("range_id") == info["id"] and s.get("status") != "deleted")
        out.append({**{k: info.get(k) for k in ("id", "start_s", "end_s", "duration_s", "width", "height", "title", "channel", "platform")},
                    "key": f"{work.name}/{info['id']}", "mb": round(video.stat().st_size / 1e6), "clips": made,
                    "mtime": int(video.stat().st_mtime * 1000)})
    return sorted(out, key=lambda r: -r["mtime"])


def wave_peaks(d: Path, cfg, bins: int = 480, name: str = "source.mp4") -> dict:
    """The sound of a clip (or a downloaded part) as ``bins`` loudness values between 0 and 1 over its whole length."""
    cache = d / "wave.json"
    src = d / name
    if cache.exists() and cache.stat().st_mtime >= src.stat().st_mtime:
        return read_json(cache)
    import subprocess

    import numpy as np

    from ..core.tools import find_tool

    proc = subprocess.run([find_tool("ffmpeg", cfg.data_dir), "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                          capture_output=True, stdin=subprocess.DEVNULL, timeout=300)
    raw = proc.stdout
    if proc.returncode != 0 and len(raw) < bins * 2:
        # FFmpeg's own reason, not "no sound": a file that cannot be read is another fault than a silent one
        why = (proc.stderr.decode("utf-8", "replace").strip().splitlines() or ["FFmpeg gave no reason"])[-1][:200]
        raise ValueError(f"the sound of this video could not be read ({why})")
    x = np.abs(np.frombuffer(raw[: len(raw) // 2 * 2], dtype=np.int16).astype(np.float32))
    if len(x) < bins:
        raise ValueError("this clip has no sound to draw")
    step = len(x) // bins
    peaks = x[: step * bins].reshape(bins, step).max(axis=1)
    top = float(peaks.max()) or 1.0
    out = {"seconds": round(len(x) / 8000, 2), "peaks": [round(float(p) / top, 3) for p in peaks]}
    write_json(cache, out)
    return out


def list_clips(works: list[Path], weights: dict | None = None) -> list[Path]:
    """Clip folders of the given streams: waiting ones first, best score first; then approved, then rejected (newest first)."""
    from ..finding import scoring

    order = {"candidate": 0, "approved": 1, "rejected": 2, "deleted": 3}
    # a deleted clip is listed while it waits in the bin (its files are still there), so it can be brought back
    dirs = []
    for w in works:
        for d in clip_dirs(w):
            state = read_json(d / "clip.json", {})
            if state.get("status") != "deleted" or in_bin(d, state):
                dirs.append(d)

    def key(d: Path):
        state = read_json(d / "clip.json", {})
        status = state.get("status", "candidate")
        # A draft still being made (no video yet) goes after the finished ones, so the top of the list is always watchable.
        ready = (d / "final.mp4").exists() or (d / "source.mp4").exists()
        if status == "candidate" and state.get("trigger") == "manual":
            # Clips you cut yourself come first and stay in their own order: part 1, part 2, part 3.
            return (0, -1, -10**6, d.parent.parent.name, float(state.get("peak_s") or 0))
        first = (-int(ready), -scoring.combined(state, weights)) if status == "candidate" else (int(videos_made(d, state)), 0)
        return (order.get(status, 0), *first, "", -(d / "clip.json").stat().st_mtime)

    return sorted(dirs, key=key)


def all_states(works: list[Path]) -> list[dict]:
    """Every clip's state, including deleted ones (a deletion is a decision too)."""
    return [read_json(d / "clip.json", {}) for w in works for d in clip_dirs(w)]
