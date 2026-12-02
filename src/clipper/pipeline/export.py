"""Other things to make from approved clips, from the command line: post sheets, the narrated version, a top-moments countdown."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ..config import Config
from ..core.work import clip_dirs, done, read_json
from .common import PipelineError, all_works, open_work, select_clips

log = logging.getLogger("clipper.pipeline")  # one name in the log for every stage, as before the stages had files of their own


def stage_post(url: str, cfg: Config, only: list[str] | None = None, brief_path: str | None = None) -> list[tuple[Path, bool]]:
    """Copy approved, rendered clips and their post sheets to <data_dir>/ready/<date>/."""
    from ..posting.brief import load_brief
    from ..posting.post import export_clip

    _source, work = open_work(url, cfg)
    brief = load_brief(brief_path) if brief_path else None
    results = []
    for d in select_clips(work, only, status="approved"):
        results.append(export_clip(d, cfg.data_dir / "ready", brief))
    return results


def stage_explain(url: str, cfg: Config, only: list[str] | None = None, force: bool = False) -> list[Path]:
    """Make the narrated 'explained' version of approved clips and copy it to the ready folder."""
    import shutil

    from ..video.compose import explained

    _source, work = open_work(url, cfg)
    out = []
    for d in select_clips(work, only, status=None if only else "approved"):
        state = read_json(d / "clip.json")
        if state.get("status") in ("rejected", "deleted"):
            continue
        video = explained(d, cfg, force=force)
        day = cfg.data_dir / "ready" / time.strftime("%Y-%m-%d")
        day.mkdir(parents=True, exist_ok=True)
        target = day / f"{''.join(c for c in state.get('channel', 'clip') if c.isalnum())}_{d.name}_explained.mp4"
        shutil.copyfile(video, target)
        out.append(target)
    return out


def stage_top(cfg: Config, url: str | None = None, count: int = 5, opener: str = "", include_unapproved: bool = False) -> Path:
    """Build a 'top N moments' countdown from the best clips of one stream or of every stream."""
    from ..video.compose import top_moments

    if count < 2:
        raise PipelineError(f"--count must be 2 or more (a countdown needs at least two clips); it is {count}")
    works = [open_work(url, cfg)[1]] if url else all_works(cfg)
    pool = []
    for work in works:
        for d in clip_dirs(work):
            state = read_json(d / "clip.json", {})
            if not state:
                log.warning("clip %s/%s is left out: its clip.json cannot be read", work.name, d.name)
                continue
            ok = state.get("status") == "approved" or (include_unapproved and state.get("status") == "candidate" and state.get("ai_keep", True))
            if ok and done(d / "source.mp4"):
                pool.append((float(state.get("score") or 0), d))
    pool.sort(key=lambda x: -x[0])
    chosen = [d for _s, d in pool[:count]]
    if len(chosen) < 2:
        raise PipelineError(
            f"only {len(chosen)} usable clip(s). Approve at least 2 on the review page first"
            + ("" if include_unapproved else ", or add --include-unapproved to use drafts")
        )
    day = cfg.data_dir / "ready" / time.strftime("%Y-%m-%d")
    name = works[0].name if url else "all"
    out = day / f"top{len(chosen)}_{name}_{time.strftime('%H%M')}.mp4"
    video = top_moments(chosen, out, cfg, opener=opener)
    states = [read_json(d / "clip.json") for d in chosen]
    channels = sorted({s.get("channel", "") for s in states if s.get("channel")})
    tags, seen = [], set()
    for s in states:
        for t in s.get("tags") or []:
            if t.lower() not in seen:
                seen.add(t.lower())
                tags.append(t)
    lines = [
        f"VIDEO FILE: {video.name}",
        f"FORMAT: top {len(chosen)} moments countdown ({', '.join(channels)})",
        "",
        f"Title idea: Top {len(chosen)} {' / '.join(channels)} moments",
        "Moments, in the order shown:",
    ] + [f"  #{len(chosen) - i}  {s.get('title') or s.get('hook') or s['id']}  ({s.get('vod_url')})" for i, s in enumerate(reversed(states))] + [
        "",
        "Hashtags: " + " ".join(tags[:8]),
        "Credit: " + ", ".join(sorted({s.get('source_url', '') for s in states})),
    ]
    from ..core.work import write_text

    write_text(video.with_suffix(".txt"), "\n".join(lines) + "\n")
    return video
