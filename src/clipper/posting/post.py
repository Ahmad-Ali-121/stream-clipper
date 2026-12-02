"""Prepare approved clips for manual posting: copy the video and write a post sheet.

Nothing is uploaded. For each approved, rendered clip this writes into
<data_dir>/ready/<date>/ :
    <channel>_<clip id>.mp4     the video to upload
    <channel>_<clip id>.txt     title, description and hashtags per platform, ready to copy

Text comes from the clip's clip.json: ``title``, ``description``, ``tags``.
When those are empty, plain defaults are built from the hook and channel; they
are meant to be improved (by Claude in a session, or by hand) before posting.
"""

from __future__ import annotations

import logging
import re
import shutil
import time
from pathlib import Path

from .brief import Brief, ClipInfo, check_clip, passes
from ..finding.moments import format_time
from ..core.work import done, read_json, write_json, write_text

log = logging.getLogger(__name__)

YOUTUBE_TITLE_MAX = 100


def _tag(text: str) -> str:
    return "#" + re.sub(r"[^0-9A-Za-z_]", "", text)


def build_tags(state: dict, brief: Brief | None) -> list[str]:
    tags: list[str] = []
    for t in (brief.required_tags if brief else []) + list(state.get("tags") or []):
        t = t if t.startswith("#") else _tag(t)
        if len(t) > 1 and t.lower() not in (x.lower() for x in tags):
            tags.append(t)
    if not state.get("tags"):
        for t in (_tag(state.get("channel", "")), "#clips", "#streamer"):
            if len(t) > 1 and t.lower() not in (x.lower() for x in tags):
                tags.append(t)
    return tags


def build_caption(state: dict, brief: Brief | None) -> tuple[str, str, list[str]]:
    """(title, description, tags) for this clip, with required campaign text included."""
    title = (state.get("title") or state.get("hook") or f"{state.get('channel', 'Stream')} clip").strip()
    if state.get("part") and int(state.get("parts") or 0) > 1 and f"part {state['part']}" not in title.lower():
        title = f"{title} (Part {state['part']})"
    description = (state.get("description") or "").strip()
    credit = f"Clip from {state.get('channel')}'s stream: {state.get('source_url')}" if state.get("channel") else ""
    for phrase in brief.required_text if brief else []:
        if phrase.lower() not in (title + " " + description).lower():
            description = (description + "\n" + phrase).strip()
    description = "\n".join(x for x in (description, credit) if x)
    return title, description, build_tags(state, brief)


def campaign_check(state: dict, brief: Brief, width: int = 1080, height: int = 1920) -> list[dict]:
    """What a campaign's rules say about a clip as it stands now, before any video is made."""
    title, description, tags = build_caption(state, brief)
    start, end = float(state.get("cut_start_s", state.get("start_s", 0))), float(state.get("cut_end_s", state.get("end_s", 0)))
    clip = ClipInfo(source_url=state.get("source_url", ""), duration_s=round(end - start, 1), width=width, height=height,
                    caption=f"{title}\n{description}\n{' '.join(tags)}", has_disclosure_overlay=bool(state.get("disclosure")))
    return [{"level": i.level, "message": i.message} for i in check_clip(clip, brief)]


def post_sheet(state: dict, video_name: str, brief: Brief | None) -> tuple[str, list]:
    title, description, tags = build_caption(state, brief)
    tag_line = " ".join(tags)
    yt_title = title if len(title) <= YOUTUBE_TITLE_MAX else title[: YOUTUBE_TITLE_MAX - 1].rstrip() + "…"
    short_caption = f"{title} {tag_line}".strip()
    issues = []
    lines = [
        f"VIDEO FILE: {video_name}",
        f"SOURCE: {state.get('channel')} | {state.get('vod_url')} at {format_time(state.get('cut_start_s', state['start_s']))}",
        f"LENGTH: {state.get('duration_s')}s   SIZE: {state.get('width')}x{state.get('height')}",
        "",
        "=== YOUTUBE SHORTS ===",
        f"Title: {yt_title}",
        "Description:",
        f"{description}\n{tag_line}".strip(),
        "",
        "=== TIKTOK ===",
        f"Caption: {short_caption}",
        "",
        "=== INSTAGRAM REELS ===",
        "Caption:",
        f"{title}\n{description}\n{tag_line}".strip(),
        "",
        "=== FACEBOOK REELS ===",
        f"Caption: {short_caption}",
        "",
    ]
    if brief:
        clip = ClipInfo(
            source_url=state.get("source_url", ""),
            duration_s=float(state.get("duration_s") or 0),
            width=int(state.get("width") or 0),
            height=int(state.get("height") or 0),
            caption=f"{title}\n{description}\n{tag_line}",
            has_disclosure_overlay=bool(state.get("has_disclosure_overlay")),
        )
        issues = check_clip(clip, brief)
        lines += [f"=== CAMPAIGN: {brief.name} ===", "RESULT: " + ("passes the automatic checks" if passes(issues) else "WOULD BE REJECTED, fix before posting")]
        lines += [f"  [{'FAIL' if i.level == 'fail' else 'check by hand'}] {i.message}" for i in issues]
        lines += ["  Submit the post link to the campaign right after posting (Content Rewards: within 30 minutes).", ""]
    lines += [
        "=== SECOND ACCOUNT ===",
        "The same file and text can be used on another person's own accounts for a DIFFERENT campaign or platform.",
        "Do not submit the same clip to the same campaign twice; campaigns reject duplicates.",
    ]
    return "\n".join(lines) + "\n", issues


def _video_seconds(path: Path) -> float | None:
    """Length of a video file, or None when it cannot be read."""
    import cv2

    cap = cv2.VideoCapture(str(path))
    try:
        fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        return round(frames / fps, 2) if fps and frames else None
    finally:
        cap.release()


_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
# Which version of a clip a file-name ending stands for: a and b are the plain video, xa and xb the explainer.
VERSION_OF = {"": "a", "_A": "a", "_B": "b", "_explained": "xa", "_explained_A": "xa", "_explained_B": "xb"}


# Windows refuses nine signs in a file name. Each is swapped for a sign that looks the same and is allowed, so the file reads
# like the title. Until 2026-12-02 they were left out, and "aage kya hoga?" was saved as "aage kya hoga": Ahmad's rule is
# that a video is called what its title says. The colon, slash, bar and quote stand-ins are in Windows' own font (Segoe UI);
# the others are the full-width forms, which Windows draws from its East Asian fonts.
LOOKALIKE = {"?": "\uff1f", ":": "\ua789", '"': "\u02ba", "/": "\u2215", "\\": "\uff3c", "|": "\u01c0", "*": "\uff0a", "<": "\uff1c", ">": "\uff1e"}
_SWAP = str.maketrans(LOOKALIKE)
NAME_LIMIT = 150  # letters of a title used in a file name; no title a platform accepts is that long, so none is cut


def safe_name(text: str, limit: int = NAME_LIMIT) -> str:
    """A title as a file name Windows accepts, reading the same as the title. Empty when nothing is left.

    The nine signs Windows refuses become their look-alikes (``LOOKALIKE``); line breaks become spaces. Dots at the end stay:
    the name always gets ".mp4" after it, so "He went in anyway..." is a name Windows accepts.
    """
    text = re.sub(r"[\x00-\x1f\x7f]", " ", str(text or "").translate(_SWAP))
    text = re.sub(r"\s+", " ", text).strip()[:max(1, limit)].rstrip()
    if not text.strip(". "):
        return ""  # nothing but dots
    head, dot, rest = text.partition(".")
    if head.strip().upper() in _RESERVED:
        # Windows keeps a few names for itself (CON, NUL, COM1 ...), also with anything after a dot: "Con.fused by this.mp4" cannot be made.
        # With that first dot swapped for its look-alike the name is an ordinary one again. A title that is nothing but such a word has no name to give.
        if not rest.strip(". "):
            return ""
        text = head + "․" + rest
    return text


def export_stem(state: dict, clip_id: str, suffix: str = "", limit: int = NAME_LIMIT) -> tuple[str, bool]:
    """The name of an exported video, without ".mp4", and whether it is the clip's title.

    The title the page shows is the name: title A for the A version, title B for the B version, "(explained)" added for
    the explainer. That holds for a title written without AI too ("Lacy stream moment"): what the Title box says is what
    the file is called. Only a clip with no title at all keeps the old name: streamer_clip, with _A, _B or _explained.
    ``limit``: how many letters of the title may be used (a very long data folder path leaves less room).
    """
    key = VERSION_OF.get(suffix, "a")
    a, b = (safe_name(state.get(k), limit) for k in ("title", "title_b"))
    if key in ("b", "xb"):
        title = b if b and b.casefold() != a.casefold() else (f"{a} (B)" if a else "")
    else:
        title = a
    if title:
        return title + (" (explained)" if key.startswith("x") else ""), True
    channel = re.sub(r"[^0-9A-Za-z_-]", "", state.get("channel") or "clip") or "clip"
    return f"{channel}_{clip_id}{suffix}", False


def export_clip(clip_dir: Path, ready_root: Path, brief: Brief | None = None, video_name: str = "final.mp4",
                suffix: str = "", main: bool = True) -> tuple[Path, bool]:
    """Copy one approved clip and its post sheet to the ready folder. Returns (video path, passes brief).

    ``video_name``/``suffix`` export another version of the same clip (B version, explainer)
    beside the main one; ``main=False`` keeps that from replacing the main export's record.
    The file is named after the clip's title (see ``export_stem``). Where each version went is kept in the clip's
    ``exports``, so making it again replaces its own file instead of leaving a second copy under the old title.
    """
    import os

    state = read_json(clip_dir / "clip.json")
    final = clip_dir / video_name
    if not done(final):
        raise FileNotFoundError(f"clip {clip_dir.name} has no {video_name}; run render first")
    sheet_state = dict(state)
    if suffix.endswith("_B"):  # the B version is posted with its own title and hook
        sheet_state["title"] = state.get("title_b") or state.get("hook_b") or state.get("title")
        sheet_state["hook"] = state.get("hook_b") or state.get("hook")
    if video_name != "final.mp4":
        proc_len = _video_seconds(final)
        if proc_len:
            sheet_state["duration_s"] = proc_len
    day = ready_root / time.strftime("%Y-%m-%d")
    day.mkdir(parents=True, exist_ok=True)
    key = VERSION_OF.get(suffix, "a")
    exports = dict(state.get("exports") or {})
    before = Path(exports[key]) if exports.get(key) else None
    # Windows takes a whole path of about 260 letters. What the folder leaves over, after the longest things that can follow the
    # title (" (explained)", " (99)", ".mp4.part"), is how much of the title fits; with a usual data folder that is all of it.
    room = 250 - len(str(day)) - 1 - len(" (explained) (99).mp4.part")
    limit = max(40, min(NAME_LIMIT, room))
    stem, titled = export_stem(state, clip_dir.name, suffix, limit=limit)
    if titled and len(safe_name(state.get("title_b" if key in ("b", "xb") and str(state.get("title_b") or "").strip() else "title"), 10000)) > limit:
        log.warning("clip %s: its title is longer than a file name can be in %s, so the file is called by the first %d letters of it", clip_dir.name, day, limit)
    video, n = day / f"{stem}.mp4", 2
    same = lambda a, b: b is not None and os.path.normcase(str(a)) == os.path.normcase(str(b))  # noqa: E731
    # Another clip has this name today: keep both. That also holds for clips without a title, which are named after
    # their channel and their place in their own video: two videos can each have a clip at the same second.
    while video.exists() and not same(video, before):
        video, n = day / f"{stem} ({n}).mp4", n + 1
    tmp = video.with_name(video.name + ".part")
    try:
        shutil.copyfile(final, tmp)
        tmp.replace(video)
    finally:
        tmp.unlink(missing_ok=True)  # only still there when the copy or the swap failed (the video is open elsewhere)
    if before is not None and not same(video, before) and same(before.parent, day):
        # The same version made earlier today under another title: one video, one name.
        for old in (before, before.with_suffix(".txt"), before.with_suffix(".jpg")):
            try:
                old.unlink(missing_ok=True)
            except OSError as e:
                log.warning("the older copy %s could not be removed (%s); it is still in the ready folder", old.name, e)
    exports[key] = str(video)
    sheet, issues = post_sheet(sheet_state, video.name, brief)
    if suffix.endswith(("_A", "_B")):
        sheet += (
            "\n=== A/B TEST ===\n"
            f"This is version {suffix[-1]}. A and B are the same moment with different opening text and titles.\n"
            "Post them on different accounts or platforms and compare views after 24 hours.\n"
            "Never submit both to the same campaign: campaigns reject duplicates.\n"
        )
    write_text(video.with_suffix(".txt"), sheet)
    ok = passes(issues)
    from ..core.work import update_clip

    if not main:
        update_clip(clip_dir / "clip.json", {"exports": exports})
        return video, ok
    write_text(clip_dir / "post.txt", sheet)
    update_clip(clip_dir / "clip.json", {
        "exports": exports, "exported": str(video), "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"), "brief": brief.name if brief else None, "brief_ok": ok if brief else None,
        "brief_issues": [{"level": i.level, "message": i.message} for i in issues] if brief else []})
    return video, ok
