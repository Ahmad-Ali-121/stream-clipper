"""The pictures on the Look and branding page: one of the person's own clips drawn with the look chosen now."""

from __future__ import annotations

from pathlib import Path

from ..core.work import clip_dirs, read_json


_preview_lock = __import__("threading").Lock()


def look_preview(works: list[Path], cfg, n: int = 0) -> dict:
    """Frames for the Look and branding page: one of the person's own clips drawn with the settings as they are now.

    ``n`` picks among the newest clips that have their video and captions (0 = the newest). The frames are made again
    only when the look, the clip or the clip's text changed since the last time."""
    import hashlib

    from ..video.render import look_signature, preview_stills

    found = []
    for w in works:
        for d in clip_dirs(w):
            try:
                if (d / "source.mp4").exists() and (d / "words.json").exists():
                    found.append(((d / "clip.json").stat().st_mtime, d))
            except OSError:
                continue
    if not found:
        raise ValueError("There is no clip to show yet. Make one clip (New clips), then this preview shows your own video with these choices.")
    found.sort(key=lambda x: x[0], reverse=True)
    found = found[:12]
    import shutil

    from ..video.render import ClipBusy, preview_seconds

    base = Path(cfg.data_dir) / "tmp" / "look-preview"
    r = cfg.render
    with _preview_lock:  # one at a time: a second request waits and then finds the pictures already made
        for i in range(len(found)):
            d = found[(n + i) % len(found)][1]
            state = read_json(d / "clip.json")
            key = hashlib.sha256(repr((look_signature(cfg), bool(r.opening), r.hook_seconds, str(d), (d / "clip.json").stat().st_mtime_ns,
                                       (d / "source.mp4").stat().st_mtime_ns, (d / "words.json").stat().st_mtime_ns)).encode()).hexdigest()[:16]
            out = base / key  # its own folder: another tab, or another clip a moment later, never shows these pictures as its own
            if not all((out / f"{x}.jpg").exists() for x in ("open", "mid", "end")):
                try:
                    preview_stills(d, cfg, out, wait=False)
                except ClipBusy:
                    continue  # its video is being made right now (Make videos): show the next clip instead of waiting minutes
            keep = sorted((p for p in base.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in keep[3:]:
                if old.name != key:
                    shutil.rmtree(old, ignore_errors=True)
            return {"v": key, "clip": f"{d.parent.parent.name}/{d.name}", "title": state.get("title") or state.get("hook") or d.name, "of": len(found),
                    "has_hook": bool(state.get("hook")), "seconds": preview_seconds(cfg)}
    raise ValueError("Your clips are being made right now, so the preview has to wait. Open this page again when Make videos has finished.")
