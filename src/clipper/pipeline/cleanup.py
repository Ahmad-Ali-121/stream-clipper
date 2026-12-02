"""Disk space: clearing the downloads of rejected and finished clips, and counting what the clips take."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ..config import Config
from ..core.work import clip_dirs, read_json
from .common import all_works

log = logging.getLogger("clipper.pipeline")  # one name in the log for every stage, as before the stages had files of their own


def stage_clean(cfg: Config, dry_run: bool = False) -> tuple[int, float]:
    """Free disk space by deleting the video files of rejected clips.

    Only rejected clips are touched, and only their media (source.mp4,
    final.mp4, captions): clip.json and the transcript stay, so the record of
    what was rejected and why is kept. Returns (files removed, megabytes freed).
    """
    count, freed = 0, 0.0
    for work in all_works(cfg):
        for d in clip_dirs(work):
            if read_json(d / "clip.json", {}).get("status") not in ("rejected", "deleted"):
                continue
            for name in ("source.mp4", "final.mp4", "captions.ass", "source.part.mp4", "final.part.mp4"):
                f = d / name
                if f.exists():
                    freed += f.stat().st_size / 1e6
                    count += 1
                    if not dry_run:
                        f.unlink()
    return count, freed


CLEAR_REJECTED = ("source.mp4", "final.mp4", "final_b.mp4", "explained.mp4", "explained_b.mp4", "body.mp4", "intro_card.mp4", "intro_card_b.mp4",
                  "captions.ass", "final.ass", "source.part.mp4", "final.part.mp4", "wave.json")
CLEAR_FINISHED = ("source.mp4", "source.part.mp4", "wave.json")  # the big download only: the draft stays so the clip still plays on the page


def _clip_age_days(d: Path, now: float) -> float:
    """Days since anything about this clip last changed (its record is rewritten by every decision and edit)."""
    try:
        return (now - (d / "clip.json").stat().st_mtime) / 86400
    except OSError:
        return 0.0


def _all_made(d: Path, state: dict) -> bool:
    """Every version this clip is set to get is made and in the videos folder. One exported video is not enough: a clip
    stopped before its B version or its explainer still needs its download to make them."""
    from ..app.clips import videos_made

    return bool(state.get("exported")) and videos_made(d, state)


def auto_clean(cfg: Config, now: float | None = None, everything_rejected: bool = False) -> dict:
    """Clear the downloads of old rejected clips, and of old finished clips when that is switched on (cleanup settings).

    The clip's record stays, so the lists on the page stay as they are; finished videos in the ready folder are never
    touched. ``everything_rejected`` clears every rejected clip now, whatever its age (the "Clear now" button).
    Returns {"files", "mb"}.
    """
    now = time.time() if now is None else now
    c = cfg.cleanup
    files, freed = 0, 0.0
    for work in all_works(cfg):
        for d in clip_dirs(work):
            state = read_json(d / "clip.json", {})
            status = state.get("status")
            age = _clip_age_days(d, now)
            if status == "rejected" and (everything_rejected or (c.rejected_days > 0 and age >= c.rejected_days)):
                names = CLEAR_REJECTED
            elif status == "approved" and _all_made(d, state) and c.finished_days > 0 and age >= c.finished_days and not everything_rejected:
                names = CLEAR_FINISHED
            else:
                continue
            for name in names:
                f = d / name
                try:
                    if f.is_file():
                        size = f.stat().st_size
                        f.unlink()
                        files += 1
                        freed += size / 1e6
                except OSError as e:  # open in a player or a job: it is tried again next time
                    log.info("clip %s: %s could not be cleared now (%s)", d.name, name, e)
    if files:
        log.info("cleared %d old file(s) of rejected or finished clips, %.0f MB freed", files, freed)
    return {"files": files, "mb": round(freed)}


def disk_use(cfg: Config) -> dict:
    """How much room the clips take, in MB: {"work", "rejected", "finished", "bin", "ready"}.

    ``rejected`` and ``finished`` are what clearing would free; ``bin`` is what the bin frees when it is emptied."""
    out = {"work": 0.0, "rejected": 0.0, "finished": 0.0, "bin": 0.0, "ready": 0.0}

    def size(folder: Path) -> float:
        total = 0
        try:
            for f in folder.rglob("*"):
                if f.is_file():
                    total += f.stat().st_size
        except OSError:
            pass
        return total / 1e6

    for work in all_works(cfg):
        out["work"] += size(work)
        for d in clip_dirs(work):
            state = read_json(d / "clip.json", {})
            status = state.get("status")
            names = CLEAR_REJECTED if status == "rejected" else CLEAR_FINISHED if status == "approved" and _all_made(d, state) else ()
            there = sum((d / n).stat().st_size for n in names if (d / n).is_file()) / 1e6
            if status == "rejected":
                out["rejected"] += there
            elif names:
                out["finished"] += there
            elif status == "deleted":
                out["bin"] += sum(f.stat().st_size for f in d.iterdir() if f.is_file() and f.name != "clip.json") / 1e6
    out["ready"] = size(cfg.data_dir / "ready")
    return {k: round(v) for k, v in out.items()}
