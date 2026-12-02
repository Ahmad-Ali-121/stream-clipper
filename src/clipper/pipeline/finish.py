"""Making the videos of approved clips ("Make videos"): what each clip still needs, rendering it, and putting it in the ready folder."""

from __future__ import annotations

import logging
from pathlib import Path

from ..config import Config
from ..core.tools import ToolError
from ..core.work import done, read_json, update_clip
from .common import PipelineError, all_works, clip_label, open_work, select_clips
from .text import write_clip_copy

log = logging.getLogger("clipper.pipeline")  # one name in the log for every stage, as before the stages had files of their own


def stage_finish(cfg: Config, url: str | None = None, brief_path: str | None = None,
                 problems: list[str] | None = None, progress=None, only: tuple[str, str] | None = None,
                 stop=None, left: list[str] | None = None) -> list[tuple[Path, bool]]:
    """Render every approved clip that lacks an up-to-date render, then export it with a post sheet.

    Works across every stream, or one if ``url`` is given. Clips already exported
    and unchanged since are skipped, so this is safe to run after every review.
    A clip that cannot be made is described in ``problems`` and the rest carry on.
    ``only`` (work folder name, clip id) makes one clip's videos and leaves the others.
    ``stop()`` is asked before each clip; once it says yes the rest are left as they are, approved, and named in
    ``left``. A tool ended by Stop (``tools.Stopped``) ends the run the same way, in the middle of a clip.
    """
    from ..posting.brief import load_brief
    from ..core.tools import Stopped

    works = [open_work(url, cfg)[1]] if url else all_works(cfg)
    brief = load_brief(brief_path) if brief_path else None
    results: list[tuple[Path, bool]] = []
    from ..app.clips import videos_made

    todo = [(work, d) for work in works for d in select_clips(work, status="approved")]
    for _work, d in todo:
        st = read_json(d / "clip.json", {})
        if not isinstance(st.get("exports"), dict) and (known := known_exports(st, wants_ab(st, cfg))):
            update_clip(d / "clip.json", {"exports": known})  # exported by an older version: note where its files are
    if only:
        todo = [(work, d) for work, d in todo if (work.name, d.name) == tuple(only)]
    else:
        # The green button makes what is waiting under Approved. A clip the page shows under Done is finished and is
        # left alone: it used to be made again whenever its file had been moved out of the ready folder, the caption
        # look or the opening effects had been changed since, or version B was switched on later (reported by a
        # tester on 2026-11-25). To make a Done clip once more there is a button on its own card.
        todo = [(work, d) for work, d in todo if not videos_made(d, read_json(d / "clip.json", {}))]
    redo = {d for _work, d in todo if only and videos_made(d, read_json(d / "clip.json", {}))}  # asked for again, by its own button
    # What there is to do, counted before anything is made, so the bar on the page moves by real work:
    # one step per video to render, two per explainer (the narrator's card, then joining it to the clip).
    # A clip whose videos are all there already is not counted and not mentioned.
    sizes = []
    for _work, d in todo:
        try:
            st = read_json(d / "clip.json")
            if not isinstance(st.get("exports"), dict) and (known := known_exports(st, wants_ab(st, cfg))):
                update_clip(d / "clip.json", {"exports": known})  # exported by an older version: note where its files are
            jobs = plan_clip(d, st, cfg, brief, again=d in redo)[1]
            if not jobs and st.get("made_all") is False:
                # Marked "stopped half-way", yet nothing of it is left to make: it is finished. Without this it would
                # sit under Approved for ever, with the green button finding nothing to do for it.
                update_clip(d / "clip.json", {}, drop=("made_all",))
            # copying a finished video to the ready folder takes a moment, so only the real work is counted;
            # a clip that only needs copying still counts as one step
            sizes.append(max(1, sum(1 for job in jobs if job[0] != "copy")) if jobs else 0)
        except Exception:  # it will fail again below, where the reason is reported; it still counts as one thing to do
            sizes.append(1)
    todo, sizes = [pair for pair, size in zip(todo, sizes) if size], [size for size in sizes if size]
    from ..core import progress as bar

    steps = {"done": 0, "total": max(1, sum(sizes)), "clip": ""}

    def step(text: str) -> None:
        """One piece of work starts: the bar moves on and says what is being made."""
        steps["total"] = max(steps["total"], steps["done"] + 1)  # more turned up than was counted: never past 100%
        bar.item(steps["done"], steps["total"], f"{steps['clip']} · {text}")
        steps["done"] += 1

    for n, (work, d) in enumerate(todo):
        label = clip_label(read_json(d / "clip.json", {}), d.name)
        steps["clip"] = f"clip {n + 1} of {len(todo)}: {label}"
        before = steps["done"]
        if read_json(d / "clip.json", {}).get("status") != "approved":
            # rejected, deleted or moved to Pending while the clips before it were being made: that decision counts
            log.info("clip %s/%s is no longer approved; its videos are not made", work.name, d.name)
            steps["done"] = before + sizes[n]
            continue
        if stop and stop():
            if left is not None:
                from ..app.clips import videos_made

                left += [clip_label(st, o.name) for _w, o in todo[n:] if not videos_made(o, st := read_json(o / "clip.json", {}))]
            break
        if progress:
            progress(n, len(todo), label)
        if True:
            from ..streams.watch import note_error

            try:
                _finish_clip(work, d, cfg, brief, results, step, problems, again=d in redo)
                note_error(d, None)
                steps["done"] = max(steps["done"], before + sizes[n])
            except Stopped:  # Stop now: this clip is left unfinished, with the ones after it
                if left is not None:
                    from ..app.clips import videos_made

                    left += [clip_label(st, o.name) for _w, o in todo[n:] if not videos_made(o, st := read_json(o / "clip.json", {}))]
                for half in list(d.glob("*.part.mp4")) + list(d.glob("*.part")) + list(d.glob("*.part.jpg")) + list(d.glob("cover_try*.png")):  # the video that was being written when it ended
                    try:
                        half.unlink(missing_ok=True)
                    except OSError as e:
                        log.warning("clip %s: the half-made file %s could not be removed (%s); the next run replaces it", d.name, half.name, e)
                log.info("making the videos was stopped during clip %s/%s", work.name, d.name)
                return results
            except Exception as e:  # one bad clip must not stop the others
                # an expected failure says everything in its message; only a fault of the program gets its traceback
                log.error("clip %s/%s could not be finished: %s", work.name, d.name, e, exc_info=not isinstance(e, (ToolError, PipelineError)))
                note_error(d, f"finish failed: {e}")
                if problems is not None:
                    problems.append(f"{work.name}/{d.name}: {e}")
                steps["done"] = max(steps["done"], before + 1)  # the steps it did not get to are not left hanging in the count
    else:  # every clip was gone through (not stopped part-way)
        if progress:
            progress(len(todo), len(todo), "")
    return results


def _look_changed(state: dict, cfg: Config) -> bool:
    """Was this clip's draft made with another caption look, template or branding than the ones chosen now?
    Judged by the newest record the draft carries, so older drafts are not all remade because the record changed."""
    from ..video.render import look_signature, look_signature_v1

    if state.get("look2_used"):
        return state["look2_used"] != look_signature(cfg)
    if state.get("look_used"):
        return state["look_used"] != look_signature_v1(cfg)
    return state.get("style_used", "bold") != cfg.captions.preset


VERSION_TEXT = {"a": "the video", "b": "version B", "xa": "the explainer", "xb": "explainer B"}


def plan_clip(d: Path, state: dict, cfg: Config, brief, again: bool = False) -> tuple[bool, list[tuple[str, str, str, str]]]:
    """What "Make videos" has to do for one approved clip, worked out without making anything.

    Returns whether the main video must be rendered again, and the steps in order as (work, version, file, name ending):
    work is "render" (a video is encoded), "card" and "join" (the two halves of an explainer) or "copy" (only put in the
    ready folder). An empty list means every wanted version is made and in the ready folder already.
    """
    if not done(d / "source.mp4"):
        raise ToolError("approved, but its downloaded video is not on this computer: it was never downloaded (the draft failed), or the download was cleared "
                        "(Settings, Disk space). Its videos cannot be made from nothing. Reject it on the review page, or make the clip again from the stream")
    ab = wants_ab(state, cfg)
    # A render made before the opening effects were switched on (or off) no longer matches the settings.
    fresh = (not done(d / "final.mp4") or bool(state.get("opening_used")) != bool(cfg.render.opening)
             # a render with another caption look or other branding is stale too (older drafts only recorded the style's name)
             or _look_changed(state, cfg))
    # Which versions this clip is to have: the plain video (ticked unless the person unticked it) and the explainer.
    wanted: list[tuple[str, str, str]] = []
    if state.get("simple", True):
        wanted.append(("a", "final.mp4", "_A" if ab else ""))
        if ab:
            wanted.append(("b", "final_b.mp4", "_B"))
    if state.get("explainer"):
        if not (state.get("intro") or "").strip():
            raise ToolError("explainer ticked but there is no narration line; type one on the review page")
        wanted.append(("xa", "explained.mp4", "_explained_A" if ab else "_explained"))
        if ab:
            wanted.append(("xb", "explained_b.mp4", "_explained_B"))
    if not wanted:
        raise ToolError("neither the normal video nor the explainer is ticked for this clip; tick one under 'Versions to make' on the review page")
    known = known_exports(state, ab)
    again = again or bool(brief) or not state.get("exported") or not known  # ``again``: the person asked for this clip once more
    jobs: list[tuple[str, str, str, str]] = []
    b_planned = False
    for key, name, suffix in wanted:
        make = fresh or not done(d / name)
        if not (make or again or not known.get(key) or not Path(known[key]).exists()):
            continue  # made, unchanged and still in the ready folder
        if key in ("b", "xb") and not b_planned and (fresh or not done(d / "final_b.mp4")):
            jobs.append(("render", "b", "final_b.mp4", ""))
            b_planned = True
        if key.startswith("x") and make:
            jobs += [("card", key, name, ""), ("join", key, name, "")]
        jobs.append(("copy", key, name, suffix))
    if fresh and jobs:
        jobs.insert(0, ("render", "a", "final.mp4", ""))
    if (cfg.render.thumbnail != "off" and jobs and not state.get("exported_at") and not done(d / "cover.jpg")
            and not state.get("cover_error_mode") == cfg.render.thumbnail):
        # Thumbnails are switched on and this clip, whose videos are being made for the first time, has none yet
        # (a clip made before and made again, for a campaign, a new caption look or a moved file, is left alone). One made by hand on the
        # clip's card is kept as it is. Clips finished earlier are left alone: switching thumbnails on must not start
        # drawing one for every old clip (with ChatGPT that would spend the plan's allowance by surprise).
        jobs.append(("cover", "a", "cover.jpg", ""))
    return fresh, jobs


def _finish_clip(work: Path, d: Path, cfg: Config, brief, results: list[tuple[Path, bool]], step=None, problems: list[str] | None = None,
                 again: bool = False) -> None:
    from ..video.compose import explained
    from ..posting.post import export_clip
    from ..video.render import render_clip

    step = step or (lambda text: None)
    state = read_json(d / "clip.json")
    if not done(d / "source.mp4"):
        raise ToolError("approved, but its downloaded video is not on this computer: it was never downloaded (the draft failed), or the download was cleared "
                        "(Settings, Disk space). Its videos cannot be made from nothing. Reject it on the review page, or make the clip again from the stream")
    if "source_width" not in state or not done(d / "words.json"):
        # The draft stopped part-way while it was being made; do the missing steps now.
        from ..streams.watch import prepare_clip

        log.info("clip %s/%s: the draft was never completed; completing it now", work.name, d.name)
        step("completing the draft")
        state = prepare_clip(d, state, cfg)
    state = write_clip_copy(d, state, cfg)  # no-op unless its text was written without AI and AI is reachable now
    ab = wants_ab(state, cfg)
    fresh, jobs = plan_clip(d, state, cfg, brief, again=again)
    known = known_exports(state, ab)
    if not isinstance(state.get("exports"), dict) and known:
        update_clip(d / "clip.json", {"exports": known})  # a clip exported by an older version: note where its files are
    ready = cfg.data_dir / "ready"
    first = "a" if state.get("simple", True) else "xa"  # the version the clip's own record and post sheet describe
    if jobs:
        # Until every step below has ended the clip is not finished, whatever has been exported of it so far:
        # stopped or failed part-way, it stays under Approved and the green button completes it.
        update_clip(d / "clip.json", {"made_all": False})
    narrated: set[str] = set()
    if jobs and all(job[0] == "copy" for job in jobs):
        step("putting it in the ready folder")
    for kind, key, name, suffix in jobs:
        if kind == "render":
            step(f"rendering {VERSION_TEXT[key]}")
            if key == "a":
                render_clip(d, cfg, force=True)
                for old in ("explained.mp4", "explained_b.mp4", "final_b.mp4"):  # made with the old settings too
                    (d / old).unlink(missing_ok=True)
            else:
                render_clip(d, cfg, out_name=name, variant="b")
        elif kind == "card":
            if key not in narrated:  # the card and the join are one call; it says itself when the second half starts
                narrated.add(key)
                step(f"{VERSION_TEXT[key]}: the narrator's card")
                explained(d, cfg, variant=key[1], on_step=lambda: step(f"{VERSION_TEXT[key]}: joining it to the clip"))
        elif kind == "copy":
            if key.startswith("x") and key not in narrated:
                explained(d, cfg, variant=key[1])  # made earlier: this only gives the file back
            results.append(export_clip(d, ready, brief, video_name=name, suffix=suffix, main=key == first))
        elif kind == "cover":
            # Optional extra: a thumbnail that cannot be made never costs the clip its videos. The reason is kept on the
            # clip and reported; it is tried again when the person presses the button on the clip's card.
            from ..video import thumbs
            from ..core.tools import Stopped

            # The videos are all made at this point; the thumbnail is an extra. A stop or a crash while it is being
            # drawn must not leave the clip marked as half-made.
            update_clip(d / "clip.json", {}, drop=("made_all",))
            step("making the thumbnail" + (" with ChatGPT (one to three minutes)" if cfg.render.thumbnail == "chatgpt" else ""))
            try:
                thumbs.make_cover(d, cfg, cfg.render.thumbnail)
            except Stopped:
                raise
            except thumbs.CoverBusy as e:  # the person is making this clip's thumbnail by hand right now: theirs is the one
                log.info("clip %s/%s: %s", work.name, d.name, e)
            except Exception as e:
                log.error("clip %s/%s: the thumbnail could not be made: %s", work.name, d.name, e, exc_info=not isinstance(e, (ToolError, ValueError)))
                update_clip(d / "clip.json", {"cover_error": f"{e}", "cover_error_mode": cfg.render.thumbnail})
                if problems is not None:
                    problems.append(f"the thumbnail of {clip_label(state, d.name)}: {e}")
    now = update_clip(d / "clip.json", {}, drop=("made_all",)) if jobs else read_json(d / "clip.json", {})
    if now.get("exported") and done(d / "cover.jpg"):
        from ..video.thumbs import export_cover

        export_cover(d, Path(now["exported"]))  # the thumbnail sits beside the main video, under the same name


def wants_ab(state: dict, cfg: Config) -> bool:
    """Whether this clip comes out twice, as versions A and B. Each clip chooses for itself (``ab`` in its clip.json,
    the tick box in its editor); a clip that never chose follows render.ab_versions."""
    own = state.get("ab")
    return bool(cfg.render.ab_versions if own is None else own)


def known_exports(state: dict, ab: bool) -> dict[str, str]:
    """Where each version of a clip was exported: {"a": path, "b": ..., "xa": ..., "xb": ...}.

    Clips exported before this was recorded only kept the main file's path; the others are looked for beside it under
    the names they were given then. Empty when the main file was made without A/B and A/B is wanted now (as before:
    everything is exported again).
    """
    if isinstance(state.get("exports"), dict):
        return dict(state["exports"])
    if not state.get("exported"):
        return {}
    old = Path(state["exported"])
    if ab and not old.stem.endswith("_A"):
        return {}
    out = {"a": str(old)}
    base = old.stem[:-2] if old.stem.endswith("_A") else old.stem
    for key, suffix in (("b", "_B"), ("xa", "_explained_A" if old.stem.endswith("_A") else "_explained"), ("xb", "_explained_B")):
        other = old.with_name(f"{base}{suffix}.mp4")
        if other.exists():
            out[key] = str(other)
    return out
