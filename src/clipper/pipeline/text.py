"""Writing a clip's text: opening text, title, description, hashtags and narration lines."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ..config import Config
from ..core import progress
from ..core.work import read_json, remove, save_clip
from .common import _clip_failed, _clip_state, all_works, open_work, select_clips

log = logging.getLogger("clipper.pipeline")  # one name in the log for every stage, as before the stages had files of their own


COPY_FIELDS = ("hook", "hook_b", "title", "title_b", "description", "tags", "intro", "intro_b", "rank_line")
# Files that show a piece of text, so they are stale once that text changes.
SHOWS = {"hook": ("final.mp4", "explained.mp4"), "hook_b": ("final_b.mp4", "explained_b.mp4"),
         "intro": ("explained.mp4", "intro_card.mp4", "explained_b.mp4", "intro_card_b.mp4"), "intro_b": ("explained_b.mp4", "intro_card_b.mp4")}


def write_clip_copy(d: Path, state: dict, cfg: Config, force: bool = False) -> dict:
    """Fill a clip's hook, title, description, hashtags and narration lines.

    Uses Claude when a key is configured, otherwise plain text from the
    transcript. Hashtags come from live YouTube data when that lookup works.
    Text a person typed (on the review page or in clip.json) is never replaced:
    only fields that are empty, or that this function wrote earlier, are filled.
    """
    from ..writing import llm
    from ..writing.trends import trending

    # Text written without AI (no key then, or the call failed) is redone once AI can be reached.
    # ... and text written by the small local AI is redone once Claude can be reached.
    redo_plain = ((state.get("copy_source") == "plain" and llm.text_available(cfg))
                  or (str(state.get("copy_source") or "").startswith("local") and llm.available(cfg)))
    if state.get("copy_at") and not force and not redo_plain:
        return state
    disk_before = read_json(d / "clip.json", {})  # to tell, after the slow AI call, what a person changed meanwhile
    tags: list[str] = []
    if cfg.trends.enabled:
        try:
            ranked = trending([state.get("channel", "")] + list(cfg.trends.seeds), cfg, top=12)
            tags = [r["tag"] for r in ranked]
            state["trend_tags"] = tags
        except Exception as e:  # research is a nice-to-have; a clip must not fail because of it
            log.warning("clip %s: hashtag research failed (%s)", d.name, e)
    frames: list = []
    if llm.available(cfg) and cfg.llm.look_at_frames:
        try:
            from ..video.render import clip_frames

            frames = clip_frames(d, cfg)
        except Exception as e:  # the pictures help the rating; the text must not fail because of them
            log.warning("clip %s: no frames for AI to look at (%s); it will judge from the words only", d.name, e)
    try:
        copy = llm.write_copy(state, tags, cfg, frames)
        state["copy_source"] = f"local: {cfg.llm.local_model}" if llm.used_last() == "local" else cfg.llm.model
        state["ai_saw_frames"] = len(frames)
        state.pop("copy_problem", None)
    except llm.LlmUnavailable as e:
        log.warning("clip %s: text written WITHOUT AI: %s", d.name, e)
        copy = llm.fallback_copy(state, tags, cfg.trends.max_tags, narrator=cfg.voice.language)
        state["copy_source"] = "plain"
        state["copy_problem"] = str(e)  # shown on the review page
    # The call took a while. Text a person typed and saved meanwhile is theirs: carry on from the clip as it is now.
    now = read_json(d / "clip.json", {})
    for key in set(now) | set(disk_before):
        if now.get(key) != disk_before.get(key):  # changed on disk during the call: that is the newer truth
            if key in now:
                state[key] = now[key]
            else:
                state.pop(key, None)
    auto = set(state.get("copy_auto") or [])
    before = {k: state.get(k) for k in SHOWS}
    for key in COPY_FIELDS:
        if not state.get(key) or key in auto:
            state[key] = copy[key]
            auto.add(key)
    state["copy_auto"] = sorted(auto)
    state["ai_keep"], state["ai_reason"], state["ai_rating"] = copy["keep"], copy["reason"], copy.get("rating")
    state["copy_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    for key, files in SHOWS.items():
        if state.get(key) != before[key]:  # the text is burned in, so the old render is stale
            for name in files:
                remove(d / name)
    save_clip(d / "clip.json", state)
    return state


def stage_write(cfg: Config, url: str | None = None, only: list[str] | None = None, force: bool = False) -> int:
    """Write text for every clip that has a transcript and is not rejected."""
    works = [open_work(url, cfg)[1]] if url else all_works(cfg)
    count = 0
    todo = [d for work in works for d in select_clips(work, only if url else None)]
    progress.stage("text")
    for n, d in enumerate(todo):
        if True:
            progress.item(n, len(todo), f"clip {n + 1} of {len(todo)}")
            state = _clip_state(d)
            if not state:
                log.error("clip %s: its own record is damaged, so it is left out; delete it on the review page", d.name)
                continue
            if state.get("status") in ("rejected", "deleted") or "transcript" not in state:
                continue
            if state.get("copy_at") and not force:
                continue
            try:
                write_clip_copy(d, state, cfg, force=force)
            except Exception as e:  # one clip's text must not stop the drafts of the others
                _clip_failed(d, "writing the text", e, None)
                continue
            count += 1
    return count
