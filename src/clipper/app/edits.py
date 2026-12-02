"""Changes a person makes to one clip on the review page: its text, cut and status, its boxes (framing) and its caption words."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from ..core.work import clip_dirs, read_json, remove, write_json

log = logging.getLogger("clipper.app.review")  # the name these lines have always had in the log


EDITABLE = {"status", "hook", "hook_b", "intro", "intro_b", "explainer", "simple", "held", "disclosure", "layout", "facecam", "game", "face_corner", "face_size",
            "cut_start_s", "cut_end_s", "ab", "cover_avoid",
            "title", "title_b", "description", "tags", "notes"}
TEXT_FIELDS = ("hook", "hook_b", "intro", "intro_b", "title", "title_b", "description", "tags")


def clean_box(box, label: str) -> list[float]:
    """A box from the page as four fractions (x, y, width, height) inside the picture; a clear refusal otherwise."""
    try:
        x, y, w, h = (float(v) for v in box)
    except (TypeError, ValueError):
        raise ValueError(f"the {label} box must be four numbers: x, y, width, height") from None
    if not (0 <= x <= 0.96 and 0 <= y <= 0.96 and 0.04 <= w <= 1 and 0.04 <= h <= 1):
        raise ValueError(f"the {label} box is too small or outside the picture")
    w, h = min(w, 1 - x), min(h, 1 - y)
    return [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]


def set_framing(d: Path, body: dict, cfg) -> dict:
    """Save the face and video boxes chosen on the page for one clip and make its draft again with them.

    ``auto`` goes back to automatic framing. ``streamer`` also keeps the boxes for this streamer's new clips.
    Returns the other clips of the same video that ``others`` asked to get the same boxes (their drafts are remade by the caller).
    """
    from ..video import layout as layout_mod
    from ..video.render import render_clip

    from ..core.work import update_clip

    work, state = d.parent.parent, read_json(d / "clip.json")
    if not (d / "source.mp4").exists():
        raise ValueError("this clip has no downloaded video yet, so there is nothing to frame")
    channel = str(state.get("channel") or "")
    if body.get("auto"):
        for k in ("layout", "facecam", "game", "crop_x", "face_corner", "face_size"):
            state.pop(k, None)
        state["layout_auto"] = True
        if not body.get("keep"):  # the boxes kept for this streamer's new clips are forgotten only when asked from the box editor
            layout_mod.save_framing(channel, None, cfg)
        state = layout_mod.auto_layout(d, state, cfg)  # looks at the video: takes a few seconds
        keys = ("layout", "facecam", "game", "crop_x", "face_corner", "face_size", "layout_auto", "layout_reason")
        state = update_clip(d / "clip.json", {k: state[k] for k in keys if k in state}, drop=tuple(k for k in keys if k not in state))
        edit = None
    else:
        from ..video.render import LAYOUTS

        if body.get("layout") not in LAYOUTS:
            raise ValueError("choose what the clip shows")
        has_face = body["layout"] not in ("crop", "blur")
        if not body.get("game") or (has_face and not body.get("facecam")):
            raise ValueError("a box is missing")
        edit = {"layout": body["layout"], "game": body["game"]}
        if has_face:
            edit["facecam"] = body["facecam"]
        if body["layout"] in ("pip", "circle"):
            edit.update(face_corner=body.get("face_corner") or "top-right", face_size=body.get("face_size") or 0.36)
        state = apply_edit(work, d.name, edit)
        state["layout_auto"] = False
        state["layout_reason"] = "the whole picture, chosen by you" if body["layout"] == "blur" else "boxes set by you"
        write_json(d / "clip.json", state)
        if body.get("streamer") and channel:
            layout_mod.save_framing(channel, {**state, "source": [state.get("source_width"), state.get("source_height")]}, cfg)
    try:
        for name in RENDERS:
            remove(d / name)
        render_clip(d, cfg)
    except Exception as e:
        if not edit:
            raise
        # The boxes are on the clip already; saying "not saved" would be untrue and the person would set them again.
        log.error("clip %s: its boxes were saved, but its draft could not be made again: %s", d.name, e, exc_info=not isinstance(e, ValueError))
        raise ValueError(f"the boxes are saved, but the draft could not be made again with them: {e}. "
                         "Press \"Make this video's drafts again\" on the clip once that is sorted out") from e
    others: list[Path] = []
    skipped: list[str] = []
    if edit and body.get("others"):
        for o in clip_dirs(work):
            st = read_json(o / "clip.json", {})
            same = (st.get("source_width"), st.get("source_height")) == (state.get("source_width"), state.get("source_height"))
            if o != d and same and (o / "source.mp4").exists() and st.get("status") in ("candidate", "approved"):
                try:
                    apply_edit(work, o.name, edit)
                    for name in RENDERS:
                        remove(o / name)
                    update_clip(o / "clip.json", {"layout_auto": False, "layout_reason": "boxes set by you"})
                    others.append(o)
                except (ValueError, KeyError) as e:  # one clip that cannot take the boxes must not stop the rest
                    log.warning("clip %s: the boxes were not applied: %s", o.name, e)
                    skipped.append(o.name)
    return {"others": others, "skipped": skipped}


def apply_edit(work: Path, cid: str, edit: dict) -> dict:
    """Validate and apply one review edit to a clip's clip.json. Returns the new state.

    Done under the same lock as ``work.update_clip``: a step that finishes this clip's export at the same moment
    (and records where the file went) and an edit made on the page can then never overwrite each other.
    """
    from ..core.work import _update_lock, clip_lock

    # (the path is put together here: asking for the clip's folder would create one for a clip that does not exist)
    with _update_lock, clip_lock(work / "clips" / cid / "clip.json"):  # the second one also holds off the watcher, a separate program
        return _apply_edit(work, cid, edit)


def _apply_edit(work: Path, cid: str, edit: dict) -> dict:
    d = work / "clips" / cid
    path = d / "clip.json"
    if not re.fullmatch(r"[0-9a-z]+", cid) or not path.exists():
        raise KeyError(f"no such clip: {cid}")
    unknown = set(edit) - EDITABLE
    if unknown:
        raise ValueError(f"fields cannot be edited here: {', '.join(sorted(unknown))}")
    if "status" in edit and edit["status"] not in ("candidate", "approved", "rejected"):
        raise ValueError("status must be candidate, approved or rejected")
    from ..video.render import FACE_CORNERS, LAYOUTS

    if edit.get("layout") not in (None, "", *LAYOUTS):
        raise ValueError(f"the layout must be one of: {', '.join(LAYOUTS)}, or empty for automatic")
    if edit.get("face_corner") not in (None, "", *FACE_CORNERS):
        raise ValueError(f"the face corner must be one of: {', '.join(FACE_CORNERS)}")
    if edit.get("face_size") not in (None, ""):
        try:
            edit = {**edit, "face_size": round(min(0.6, max(0.18, float(edit["face_size"]))), 2)}
        except (TypeError, ValueError):
            raise ValueError("the face size must be a number between 0.18 and 0.6") from None
    state = read_json(path)
    edit = dict(edit)
    for name, label in (("facecam", "face"), ("game", "video")):
        if edit.get(name):
            edit[name] = clean_box(edit[name], label)
        elif name in edit:
            edit[name] = None
    if "ab" in edit:
        edit["ab"] = bool(edit["ab"])
    if "cover_avoid" in edit:
        edit["cover_avoid"] = " ".join(str(edit["cover_avoid"] or "").split())[:500]
    if isinstance(edit.get("tags"), str):  # the page sends hashtags as one line of text
        edit["tags"] = ["#" + t.lstrip("#") for t in re.split(r"[\s,]+", edit["tags"]) if t.strip("#")]
    try:
        start = float(edit.get("cut_start_s", state.get("cut_start_s", state["start_s"])))
        end = float(edit.get("cut_end_s", state.get("cut_end_s", state["end_s"])))
        if start != start or end != end:
            raise ValueError
    except (TypeError, ValueError):  # a box left empty arrives as nothing at all
        raise ValueError("type a number of seconds in both the Start and the End box") from None
    lo = float(state.get("fetch_start_s", state["start_s"]))
    hi = float(state.get("fetch_end_s", state["end_s"]))
    # The trimmer's handles move in half seconds; one pulled all the way to an edge can land a fraction outside the
    # video that was downloaded. That is the edge itself, not a mistake.
    if lo - 0.6 <= start < lo:
        start = lo
    if hi < end <= hi + 0.6:
        end = hi
    for name, value in (("cut_start_s", start), ("cut_end_s", end)):
        if name in edit:
            edit[name] = value
    if not (lo <= start < end <= hi):
        raise ValueError(f"cut must stay inside the fetched range {lo:g}-{hi:g} seconds and start before it ends")
    def shown(st: dict) -> tuple:
        """What is burned into the video, compared by meaning: an unset cut is the moment's own, None and "" are the same."""
        return (st.get("hook") or "", (st.get("layout") or "", tuple(st.get("facecam") or ()), tuple(st.get("game") or ()),
                                       st.get("face_corner") or "", st.get("face_size") or 0), bool(st.get("disclosure")),
                round(float(st.get("cut_start_s", st["start_s"])), 2), round(float(st.get("cut_end_s", st["end_s"])), 2))

    before = shown(state)
    text_before = {k: state.get(k) or ("" if k != "tags" else []) for k in TEXT_FIELDS}
    status_before = state.get("status", "candidate")
    for name in ("simple", "held", "explainer", "disclosure"):
        if name in edit:
            edit[name] = bool(edit[name])
    state.update(edit)
    if not state.get("simple", True) and not state.get("explainer"):
        raise ValueError("a clip needs at least one version: tick the normal video or the explainer")
    # Pending is a shelf for clips taken back from Approved; a clip that is approved or rejected again leaves it.
    if state.get("status", "candidate") != "candidate":
        if edit.get("held"):
            raise ValueError("only a clip that is back in review can be put in Pending")
        state.pop("held", None)
    if state.get("status", "candidate") != status_before:
        import time as _time

        now = _time.strftime("%Y-%m-%d %H:%M:%S")
        state["decided_at"] = now
        state["status_log"] = (state.get("status_log") or [])[-9:] + [{"at": now, "from": status_before, "to": state["status"], "by": "you"}]
    # Text a person changed here is theirs: the automatic writer must not replace it later.
    typed = {k for k, v in text_before.items() if (state.get(k) or ("" if k != "tags" else [])) != v}
    if typed:
        state["copy_auto"] = [k for k in state.get("copy_auto") or [] if k not in typed]
    if typed & {"title", "title_b", "description", "tags"}:
        # The finished file is named after the title and its text file holds all four: both are out of date now.
        # The clip goes back to Approved; "Make videos" only copies it again under the new name (nothing is rendered).
        state.pop("exported", None)
    # A choice made by a person is final: automatic layout and cut snapping must not undo it.
    after = shown(state)
    if after[1] != before[1]:
        state["layout_auto"] = False
    if after[3:] != before[3:]:
        state["cut_auto"] = False
    stale: set[str] = set()
    if before != after:  # the rendered files no longer match; render again
        stale |= {"final.mp4", "final_b.mp4", "body.mp4", "explained.mp4", "explained_b.mp4", "intro_card.mp4", "intro_card_b.mp4", "still.png"}
    if "hook_b" in typed:
        stale |= {"final_b.mp4", "explained_b.mp4"}
    if "intro" in typed:
        stale |= {"explained.mp4", "intro_card.mp4", "explained_b.mp4", "intro_card_b.mp4"}
    if "intro_b" in typed:
        stale |= {"explained_b.mp4", "intro_card_b.mp4"}
    remove_all_or_none(d, stale)  # FileInUse (a ValueError) if one is playing: the page shows why, the edit is not saved, and no video is lost
    write_json(path, state, reopen="status" in edit)  # only a press on this page may move a decided clip back to review
    return state


def remove_all_or_none(d: Path, names) -> None:
    """Delete these files of a clip, or none of them.

    Each is first given another name, which Windows refuses while the file is open (a video playing on the page). Only when
    all of them could be renamed are they deleted; if one is in use the others get their names back and ``FileInUse`` is
    raised. Removing them one by one left a clip with half its videos gone and the edit that asked for it not saved.
    """
    import time

    from ..core.work import FileInUse

    aside: list[tuple[Path, Path]] = []
    try:
        for name in sorted(names):
            f = d / name
            if not f.exists():
                continue
            other = f.with_name(f.name + ".deleting")
            end = time.monotonic() + 1.5
            while True:
                try:
                    remove(other)  # one left by an earlier try
                    f.rename(other)
                    break
                except PermissionError:
                    if time.monotonic() >= end:
                        raise FileInUse(f"the file {f.name} of clip {d.name} is in use right now: its video is playing, or a job is "
                                        "still working on it. Pause the video or wait for the job, then try again.") from None
                    time.sleep(0.1)
            aside.append((f, other))
    except Exception:
        for f, other in reversed(aside):  # nothing is deleted: every file gets its name back
            try:
                other.rename(f)
            except OSError as e:
                log.error("clip %s: %s could not be given its name back after a refused edit (%s); it is still there as %s", d.name, f.name, e, other.name)
        raise
    for _f, other in aside:
        remove(other)


RENDERS = ("final.mp4", "final_b.mp4", "body.mp4", "explained.mp4", "explained_b.mp4", "intro_card.mp4", "intro_card_b.mp4", "still.png")


def save_words(d: Path, words: list) -> int:
    """Replace the caption words of a clip (times stay relative to source.mp4). Returns how many are left."""
    clean: list[dict] = []
    for w in words:
        text = str(w.get("word", "")).strip()
        start, end = float(w["start"]), float(w["end"])
        if not text:
            continue  # an emptied word is a deleted word
        if not (0 <= start <= end):
            raise ValueError(f"a caption word has an impossible time ({start}-{end})")
        clean.append({**{k: v for k, v in w.items() if k not in ("word", "start", "end")}, "word": text, "start": start, "end": end})
    clean.sort(key=lambda w: w["start"])
    for name in RENDERS:  # captions are burned into every render; if one is in use, nothing has been changed yet
        remove(d / name)
    write_json(d / "words.json", clean)
    from ..core.work import update_clip

    update_clip(d / "clip.json", {"transcript": " ".join(w["word"] for w in clean), "words_edited": True})
    return len(clean)
