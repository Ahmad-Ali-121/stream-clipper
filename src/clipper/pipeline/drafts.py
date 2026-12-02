"""Making the drafts: download each clip's part of the stream, write down its words, draw the draft video.

``stage_run`` is the whole way from a link to drafts ready for review.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ..config import Config
from ..core import progress
from ..core.sources import Source
from ..core.work import done, free_gb, read_json, save_clip, update_clip, write_json
from ..streams.fetch import fetch_range, probe
from .common import MIN_FREE_GB, PipelineError, _clip_failed, _clip_state, open_work, select_clips
from .find import stage_find
from .text import stage_write

log = logging.getLogger("clipper.pipeline")  # one name in the log for every stage, as before the stages had files of their own


def stage_fetch(url: str, cfg: Config, only: list[str] | None = None, failed: list[str] | None = None) -> list[Path]:
    """Download each selected clip's range (plus padding) as source.mp4."""
    source, work = open_work(url, cfg)
    fetched: list[Path] = []
    dirs = select_clips(work, only)
    progress.stage("download")
    for n, d in enumerate(dirs):
        progress.item(n, len(dirs), f"clip {n + 1} of {len(dirs)}")
        try:
            out = _fetch_one(source, d, cfg)
        except PipelineError:
            raise  # the disk is full: no point trying the rest
        except Exception as e:
            _clip_failed(d, "download", e, failed)
            continue
        if out:
            fetched.append(out)
    return fetched


def _fetch_one(source: Source, d: Path, cfg: Config) -> Path | None:
    state = read_json(d / "clip.json")
    if state.get("status") in ("rejected", "deleted"):
        return None
    out = d / "source.mp4"
    if done(out) and "fetch_start_s" not in state:
        # A video with no record of where in the stream it starts (an older version stopped at the wrong moment):
        # every cut made from it would be wrong, so it is downloaded again.
        log.warning("clip %s: its downloaded video has no start time recorded; downloading it again", d.name)
        out.unlink()
    if not done(out):
        if free_gb(cfg.data_dir) < MIN_FREE_GB:
            raise PipelineError(
                f"less than {MIN_FREE_GB:.0f} GB free on {cfg.data_dir.anchor}; delete old work folders before fetching more"
            )
        fetch_start = max(0.0, state["start_s"] - cfg.fetch.pad_s)
        fetch_end = state["end_s"] + cfg.fetch.pad_s
        t0 = time.monotonic()
        part = d.parent.parent / "ranges" / str(state.get("range_id") or "-") / "range.mp4"
        info = read_json(part.with_name("range.json"), {}) if state.get("range_id") else {}
        if info.get("ready") and done(part):
            # Already on this computer: cut it out of the downloaded part instead of downloading it again.
            from ..core.sources import local_source

            base = float(info["start_s"])
            fetch_start, fetch_end = max(base, fetch_start), min(base + float(info["duration_s"]), fetch_end)
            fetch_range(local_source(part), fetch_start - base, fetch_end - base, out, cfg)
        else:
            fetch_range(source, fetch_start, fetch_end, out, cfg)
        # Now: a stop during the next steps must not leave a video with no start time. Only these three are written,
        # onto the clip as it is on disk now: the download took a while and the person may have edited the clip meanwhile.
        state = update_clip(d / "clip.json", {"fetch_start_s": fetch_start, "fetch_end_s": fetch_end, "fetch_seconds": round(time.monotonic() - t0, 1)})
        log.info("clip %s: fetched %.0fs of video in %.0fs (%.1f MB)", d.name, fetch_end - fetch_start, state["fetch_seconds"], out.stat().st_size / 1e6)
    before = dict(state)
    info = probe(out, cfg)
    state.update({"source_width": info["width"], "source_height": info["height"], "source_duration_s": round(info["duration_s"], 2), "source_fps": round(info["fps"], 2)})
    from ..video.layout import auto_layout

    state = auto_layout(d, state, cfg)
    # Looking at the video takes seconds, and the clip may have been edited on the page meanwhile. Only what this step found
    # out is written, onto the clip as it is on disk now; writing the whole copy read at the start undid such an edit.
    update_clip(d / "clip.json", {k: v for k, v in state.items() if k not in before or before[k] != v}, drop=tuple(k for k in before if k not in state))
    return out


def stage_transcribe(url: str, cfg: Config, only: list[str] | None = None, force: bool = False, failed: list[str] | None = None) -> int:
    """Write words.json (word timestamps relative to source.mp4) for each fetched clip."""
    from ..video.transcribe import transcribe_file

    _source, work = open_work(url, cfg)
    count = 0
    dirs = select_clips(work, only)
    progress.stage("captions")
    for n, d in enumerate(dirs):
        progress.item(n, len(dirs), f"clip {n + 1} of {len(dirs)}")
        state = _clip_state(d)
        if not state:
            log.error("clip %s: its own record is damaged, so it is left out; delete it on the review page", d.name)
            continue
        if state.get("status") in ("rejected", "deleted") or not done(d / "source.mp4"):
            continue
        out = d / "words.json"
        if out.exists() and not force:
            continue
        t0 = time.monotonic()
        try:
            words, where = None, "speech model"
            if _source.platform == "youtube" and "fetch_start_s" in state:
                # YouTube has usually written the words down already: a second or two instead of minutes of listening.
                from ..streams import ytcaptions
                from ..video.transcribe import caption_script

                whole = ytcaptions.video_words(_source.url, work, cfg)
                if whole:
                    a = float(state["fetch_start_s"])
                    b = a + float(state.get("source_duration_s") or (float(state.get("fetch_end_s", state["end_s"])) - a))
                    here = ytcaptions.window(whole, a, b)
                    if here:  # none in this stretch (often only "[Music]" over loud gameplay): the speech model listens instead
                        words, where = caption_script(here, cfg), "YouTube's captions"
            if words is None:
                from ..streams.fetch import ensure_sound

                ensure_sound(d / "source.mp4", cfg)  # a video with no sound track cannot be listened to at all
                words = transcribe_file(d / "source.mp4", cfg)
            state = read_json(d / "clip.json")  # as it is now: a person may have edited the clip while it was transcribed
            state["words_from"] = where
            state["transcribe_seconds"] = round(time.monotonic() - t0, 1)
            state["transcript"] = " ".join(w["word"] for w in words)
            from ..finding import said
            from ..video.cuts import apply_snap

            heard = said.strength([{**w, "word": w.get("native") or w["word"]} for w in words], float(state.get("source_duration_s") or 0) or 60.0)
            if heard:
                state.setdefault("signals", {})["said"] = max(heard, float((state.get("signals") or {}).get("said") or 0))
            state = apply_snap(state, words, max_shift=cfg.fetch.pad_s)
            (d / "final.mp4").unlink(missing_ok=True)  # the cut may have moved; an older render is stale
            save_clip(d / "clip.json", state)
            write_json(out, words)  # last: its presence is what marks this clip's captions as done
        except Exception as e:
            _clip_failed(d, "captions", e, failed)
            continue
        log.info("clip %s: %d words in %.0fs", d.name, len(words), state["transcribe_seconds"])
        count += 1
    return count


def stage_render(url: str, cfg: Config, only: list[str] | None = None, force: bool = False, approved_only: bool = False,
                 failed: list[str] | None = None) -> list[Path]:
    """Render final.mp4 for each selected clip that has a source."""
    from ..video.render import render_clip

    _source, work = open_work(url, cfg)
    rendered: list[Path] = []
    dirs = select_clips(work, only, status="approved" if approved_only else None)
    progress.stage("draft")
    for n, d in enumerate(dirs):
        progress.item(n, len(dirs), f"clip {n + 1} of {len(dirs)}")
        state = _clip_state(d)
        if not state:
            log.error("clip %s: its own record is damaged, so it is left out; delete it on the review page", d.name)
            continue
        if state.get("status") in ("rejected", "deleted") or not done(d / "source.mp4"):
            continue
        try:
            rendered.append(render_clip(d, cfg, force=force))
        except Exception as e:
            _clip_failed(d, "making the draft video", e, failed)
    return rendered


def stage_run(url: str, cfg: Config, top: int | None = None, mode: str | None = None, refresh_chat: bool = False,
              signals: str | None = None, ai: bool = False) -> Path:
    """find -> fetch -> transcribe -> render drafts, ready for review."""
    work, _clips = stage_find(url, cfg, top=top, mode=mode, refresh_chat=refresh_chat, signals=signals, ai=ai)
    failed: list[str] = []
    stage_fetch(url, cfg, failed=failed)
    stage_transcribe(url, cfg, failed=failed)
    stage_write(cfg, url)  # opening text, titles and the AI rating, before rendering: the opening text is burned into the draft
    made = stage_render(url, cfg, failed=failed)
    if failed:
        log.warning("%d draft(s) made; %d clip(s) could not be made and show their reason on the review page: %s",
                    len(made), len(set(failed)), ", ".join(sorted(set(failed))))
    return work
