"""The bin: a deleted clip waits here for a few days and can be brought back; after that it is removed for good."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from ..core.work import FileInUse, clip_dirs, read_json, remove, write_json

log = logging.getLogger("clipper.app.review")  # the name these lines have always had in the log


class ClipInUse(ValueError):
    """A clip's file is open in another program, so it cannot be deleted yet."""


def bin_clip(d: Path) -> float:
    """Put a clip in the bin: it leaves every list, but its files stay until the bin's days are over, so it can be brought back.

    Returns the megabytes that emptying the bin will free. A clip whose record cannot be read cannot wait in the bin
    (there is nothing to bring back to): the caller deletes it for good instead."""
    from ..core.work import update_clip

    state = read_json(d / "clip.json")
    if state.get("status") == "deleted":
        return 0.0
    mb = sum(f.stat().st_size for f in d.iterdir() if f.is_file() and f.name != "clip.json") / 1e6
    update_clip(d / "clip.json", {"status": "deleted", "deleted_at": time.time(), "was_status": state.get("status", "candidate"), "was_held": bool(state.get("held"))})
    return mb


def restore_clip(d: Path) -> dict:
    """Bring a clip back from the bin, to the list it was in."""
    from ..core.work import update_clip

    state = read_json(d / "clip.json")
    if state.get("status") != "deleted" or not in_bin(d, state):
        raise ValueError("this clip is not in the bin any more: its files were removed for good")
    # reopen: a clip that was still to review goes back to review, and that is the person's own press (Bring back)
    return update_clip(d / "clip.json", {"status": state.get("was_status") or "candidate", "held": bool(state.get("was_held"))},
                       drop=("deleted_at", "was_status", "was_held"), reopen=True)


def in_bin(d: Path, state: dict) -> bool:
    """A deleted clip that was put in the bin and whose days there are not over (emptying the bin takes ``deleted_at`` away
    with the files). It does not need a video file: a rejected clip whose downloads were cleared, or a draft that failed,
    is in the bin too, and is removed with the others when its days are over."""
    return state.get("status") == "deleted" and bool(state.get("deleted_at")) and any(f.is_file() and f.name != "clip.json" and not f.name.endswith((".lock", ".tmp")) for f in d.iterdir())


def empty_old_bin(works: list[Path], days: float, everything: bool = False) -> int:
    """Remove for good the clips whose days in the bin are over (or, with ``everything``, all of them). Returns how many."""
    gone = 0
    for w in works:
        for d in clip_dirs(w):
            try:
                state = read_json(d / "clip.json", {})
                if in_bin(d, state) and (everything or time.time() - float(state.get("deleted_at") or 0) >= days * 86400):
                    delete_clip(d)
                    gone += 1
            except (OSError, ValueError) as e:  # in use, or unreadable: it is tried again at the next look
                log.info("clip %s in the bin could not be removed yet (%s)", d.name, e)
    if gone:
        log.info("%d clip(s) left the bin for good", gone)
    return gone


def delete_clip(d: Path) -> float:
    """Delete a clip: every file in its folder goes, megabytes freed are returned.

    clip.json stays, marked "deleted", so the page hides the clip and no later run makes it again.
    Finished videos already exported to the ready folder are yours and are not touched.
    """
    path = d / "clip.json"
    # A clip whose own record is damaged can still be deleted: that is the one thing a person can do about it on the page.
    state = read_json(path, {})
    state.setdefault("id", d.name)
    freed = 0
    busy: list[str] = []
    # All or nothing. Every file is first set aside under another name, which Windows refuses for a file that is open
    # (a job is still working on this clip, or its video is playing). If one refuses, the others get their names back
    # and the clip is left whole; only when all could be set aside are they removed.
    aside: list[tuple[Path, Path]] = []
    for f in sorted((f for f in d.iterdir() if f.is_file() and f.name != "clip.json"), key=lambda f: f.suffix != ".mp4"):
        if f.name.endswith(".lock"):
            continue  # another program is writing this clip's record this instant; its lock is not the clip's
        if f.name.endswith(".deleting"):  # left by a deletion that was interrupted
            aside.append((f, f))
            continue
        try:
            f.rename(f.with_name(f.name + ".deleting"))
            aside.append((f, f.with_name(f.name + ".deleting")))
        except FileNotFoundError:
            continue  # a job renamed it away this instant
        except FileExistsError:
            aside.append((f, f))
        except PermissionError:
            busy.append(f.name)
            break
    if busy:
        for f, moved in aside:
            if moved != f:
                try:
                    moved.rename(f)
                except OSError as e:
                    log.error("clip %s: %s could not get its name back after a refused delete: %s", d.name, f.name, e)
    else:
        for _f, moved in aside:
            try:
                size = moved.stat().st_size
                remove(moved, wait_s=0.5)
                freed += size
            except FileNotFoundError:
                continue
            except FileInUse:
                log.warning("clip %s: %s could not be removed yet; it goes the next time this clip is deleted or cleaned up", d.name, moved.name)
    if busy:
        raise ClipInUse(f"this clip cannot be deleted right now: its file {busy[0]} is in use. A job is still working on it "
                        "(press Stop where you started it, or wait for it to end), or its video is playing. Then delete it again.")
    import time as _time

    now = _time.strftime("%Y-%m-%d %H:%M:%S")
    state["status_log"] = (state.get("status_log") or [])[-9:] + [{"at": now, "from": state.get("status", "candidate"), "to": "deleted", "by": "you"}]
    state["status"], state["decided_at"] = "deleted", now
    state.pop("error", None)
    write_json(path, state)
    return freed / 1e6
