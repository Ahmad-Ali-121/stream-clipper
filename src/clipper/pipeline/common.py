"""What every stage shares: a video's work folder, its clips in order, a clip's record and a clip's name in a few words."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ..config import Config
from ..core.sources import Source, parse_source
from ..core.tools import ToolError
from ..core.work import clip_dirs, read_json, work_dir

log = logging.getLogger("clipper.pipeline")  # one name in the log for every stage, as before the stages had files of their own


MIN_FREE_GB = 2.0


class PipelineError(RuntimeError):
    pass


def open_work(url: str, cfg: Config) -> tuple[Source, Path]:
    source = parse_source(url)
    return source, work_dir(cfg.data_dir, source)


def _clip_state(d: Path) -> dict | None:
    """A clip's record, or None when it really is damaged. A file that only cannot be opened this instant (another
    program is putting its copy in place) is tried again: a good clip must never be called damaged."""
    for attempt in range(10):
        try:
            state = read_json(d / "clip.json")
            return state if isinstance(state, dict) and state else None
        except OSError:
            time.sleep(0.1)
        except ValueError:
            return None
    return None


def select_clips(work: Path, only: list[str] | None = None, status: str | None = None) -> list[Path]:
    """Clip folders ordered best-first, optionally limited to given ids and/or a status."""
    dirs = clip_dirs(work)
    if only:
        wanted = set(only)
        missing = wanted - {d.name for d in dirs}
        if missing:
            raise PipelineError(f"no such clip(s): {', '.join(sorted(missing))}. Known: {', '.join(d.name for d in dirs)}")
        dirs = [d for d in dirs if d.name in wanted]
    if status:
        dirs = [d for d in dirs if read_json(d / "clip.json", {}).get("status") == status]
    return sorted(dirs, key=lambda d: read_json(d / "clip.json", {}).get("rank", 999))


def _clip_failed(d: Path, step: str, e: Exception, failed: list[str] | None) -> None:
    """A clip that cannot go through a step keeps its reason, shown on the review page; the other clips carry on."""
    from ..streams.watch import note_error

    log.error("clip %s: %s failed: %s", d.name, step, e, exc_info=not isinstance(e, (ToolError, PipelineError, ValueError)))
    note_error(d, f"{step} failed: {e}")
    if failed is not None:
        failed.append(d.name)


def all_works(cfg: Config) -> list[Path]:
    root = cfg.data_dir / "work"
    return sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []


def clip_label(state: dict, clip_id: str) -> str:
    """A clip in a few words a person recognises: its title, or the streamer and the clip's number when it has none."""
    from ..posting.post import export_stem

    stem, titled = export_stem(state, clip_id)
    if state.get("copy_source") == "plain" and "title" in (state.get("copy_auto") or []):
        titled = False  # written without AI: every clip of the streamer has that same title, so it does not tell them apart
    return stem if titled else f"{state.get('channel', '')} {clip_id}".strip()
