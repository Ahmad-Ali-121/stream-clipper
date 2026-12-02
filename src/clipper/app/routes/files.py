"""Files that go to the page (videos, thumbnails, preview pictures, fonts) and files that come from it (uploads)."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from ..look_preview import look_preview

log = logging.getLogger("clipper.app.review")  # the name these lines have always had in the log


class FileRoutes:
    """The file branches of the review page's request handler (see ``review.serve``).

    Each method is one branch of ``do_GET`` or ``do_POST``, moved here as it was. ``self`` is the request handler;
    what the branch needs of the running page (settings, controls, the videos by name) is handed to it."""

    def get_font(self, m):
        """GET /fonts/<file>.ttf: a font that comes with the program."""
        # A font that comes with the program, so the page can show its caption sample in that very font.
        from ...video import fonts

        if m.group(1) not in {f["file"] for f in fonts.bundled()}:
            return self._send(404, b"no such font", "text/plain")
        return self._send(200, (fonts.FONT_DIR / m.group(1)).read_bytes(), "font/ttf")

    def get_look_preview(self, cfg, control, by_name):
        """GET /api/look/preview: make the pictures for the Look and branding page."""
        from ...core.tools import ToolError

        try:
            n = int((re.search(r"[?&]n=(\d{1,3})", self.path) or [0, 0])[1])
            return self._send(200, json.dumps(look_preview(list(by_name.values()), control.reload() if control else cfg, n)).encode(), "application/json")
        except (ValueError, ToolError) as e:
            return self._send(400, str(e).encode("utf-8", "replace"), "text/plain")
        except Exception as e:
            log.error("the preview for the Look and branding page could not be made: %s", e, exc_info=True)
            return self._send(500, f"{type(e).__name__}: {e}".encode("utf-8", "replace"), "text/plain")

    def get_look_preview_picture(self, m, cfg, control):
        """GET /api/look/preview/open.jpg, mid.jpg or end.jpg: one of those pictures."""
        v = re.search(r"[?&]v=([0-9a-f]{16})(&|$)", self.path)  # which look these pictures belong to
        f = Path((control.cfg if control else cfg).data_dir) / "tmp" / "look-preview" / (v.group(1) if v else "-") / f"{m.group(1)}.jpg"
        if not f.exists():
            return self._send(404, b"no preview has been made yet", "text/plain")
        return self._send(200, f.read_bytes(), "image/jpeg")

    def get_cover(self, m, by_name):
        """GET /media/<video>/<clip>/cover.jpg: the clip's thumbnail."""
        f = by_name[m.group(1)] / "clips" / m.group(2) / "cover.jpg"
        if not f.exists():
            return self._send(404, b"this clip has no thumbnail yet", "text/plain")
        return self._send(200, f.read_bytes(), "image/jpeg")

    def get_video(self, by_name):
        """GET /media/...mp4: a clip's video or a downloaded part, whole or the piece the browser asks for."""
        m = re.fullmatch(r"/media/([A-Za-z0-9_-]+)/([0-9a-z]+)/(final|final_b|explained|explained_b|source)\.mp4", self.path.split("?")[0])
        rm = re.fullmatch(r"/media/([A-Za-z0-9_-]+)/([0-9a-z]+-[0-9a-z]+)/range\.mp4", self.path.split("?")[0])
        if rm and rm.group(1) in by_name:
            f = by_name[rm.group(1)] / "ranges" / rm.group(2) / "range.mp4"
        elif not m or m.group(1) not in by_name:
            return self._send(404, b"not found", "text/plain")
        else:
            f = by_name[m.group(1)] / "clips" / m.group(2) / f"{m.group(3)}.mp4"
        if not f.exists():
            return self._send(404, b"not found", "text/plain")
        size = f.stat().st_size
        start, end = 0, size - 1
        rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "") or "")
        if rng and (rng.group(1) or rng.group(2)):  # browsers need byte ranges to seek in a video
            if rng.group(1):
                start = int(rng.group(1))
                end = min(int(rng.group(2)), size - 1) if rng.group(2) else size - 1
            else:
                start = max(0, size - int(rng.group(2)))
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            at, left = start, end - start + 1
            while left > 0:
                # Opened for each piece only: a browser can keep a video's connection waiting for minutes, and a file
                # held open that long could not be replaced or deleted (Windows), so edits and deletes would be refused.
                with f.open("rb") as fh:
                    fh.seek(at)
                    chunk = fh.read(min(256 * 1024, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                at += len(chunk)
                left -= len(chunk)
        except (BrokenPipeError, ConnectionError):
            pass  # the browser stopped the download (seek or page close)
        except OSError as e:
            log.info("stopped sending %s: %s", f.name, e)  # the file was replaced or deleted while it was being watched

    def post_brand_file(self, cfg, control):
        """POST /api/brand/upload: a logo, music or card picture chosen on the page."""
        from ..review import RUNNING_STAMP  # asked for here: review.py is the file that brings this one in

        # Your logo or music file: kept under the data folder, then set as the one to use.
        from urllib.parse import parse_qs, urlparse

        q = parse_qs(urlparse(self.path).query)
        kind = (q.get("kind") or [""])[0]
        ext = Path((q.get("name") or [""])[0]).suffix.lower()
        allowed = {"logo": (".png", ".jpg", ".jpeg", ".webp", ".gif"), "music": (".mp3", ".m4a", ".wav", ".ogg", ".aac", ".flac"),
                   "card": (".png", ".jpg", ".jpeg", ".webp")}
        if kind not in allowed or ext not in allowed[kind]:
            return self._send(400, ("a logo must be an image (png, jpg, webp, gif); music must be a sound file (mp3, m4a, wav, ogg)").encode(), "text/plain")
        left = int(self.headers.get("Content-Length", "0"))
        if not 0 < left <= 60_000_000:
            return self._send(400, b"the file is empty or larger than 60 MB", "text/plain")
        folder = cfg.data_dir / "brand"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{kind}{ext}"
        data = self.rfile.read(left)
        if len(data) != left:
            return self._send(400, b"the file did not arrive completely; try again", "text/plain")
        arriving = folder / f"{kind}.arriving"
        arriving.write_bytes(data)
        for old in folder.glob(f"{kind}.*"):
            if old != arriving:
                old.unlink(missing_ok=True)
        arriving.replace(target)
        result = control.save({"card_image": str(target), "card_bg": "image"} if kind == "card" else {f"brand_{kind}": str(target)})
        return self._send(200, json.dumps({**result, "stamp": RUNNING_STAMP}).encode(), "application/json")

    def post_video_file(self, cfg):
        """POST /api/upload: a video file chosen on the page."""
        # A video file chosen on the page is saved under the data folder, piece by piece, and its path is given back.
        from urllib.parse import parse_qs, urlparse

        name = re.sub(r"[^A-Za-z0-9 ._()-]+", "_", (parse_qs(urlparse(self.path).query).get("name") or ["video.mp4"])[0])[-120:] or "video.mp4"
        if not name.lower().endswith((".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".ts", ".flv")):
            return self._send(400, b"that does not look like a video file (mp4, mkv, mov, webm, avi)", "text/plain")
        folder = cfg.data_dir / "uploads"
        folder.mkdir(parents=True, exist_ok=True)
        target, left = folder / name, int(self.headers.get("Content-Length", "0"))
        if left <= 0:
            return self._send(400, b"the file arrived empty", "text/plain")
        # Another video under a name used before gets a name of its own: a video is known by its path, so it
        # would otherwise be taken for the earlier one (its length, its clips, its downloaded parts).
        # The same file sent again (same size) keeps its name, so its clips stay with it.
        n = 1
        while target.exists() and target.stat().st_size != left:
            n += 1
            target = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        from ...core.work import free_gb

        if free_gb(cfg.data_dir) < left / 1e9 + 2:
            return self._send(400, b"not enough free disk space for this file", "text/plain")
        part = target.with_name(target.name + ".part")
        with part.open("wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(1024 * 1024, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left:
            part.unlink(missing_ok=True)
            return self._send(400, b"the file did not arrive completely; try again", "text/plain")
        part.replace(target)
        log.info("video file received: %s (%.0f MB)", target, target.stat().st_size / 1e6)
        return self._send(200, json.dumps({"path": str(target)}).encode("utf-8"), "application/json")

    def post_voice_sample(self, control):
        """POST /api/voice/sample: one short line in the narrator voice."""
        # One short line in the narrator voice as it is set now. With ElevenLabs this uses a few characters of the plan.
        from ...video import tts
        from ...core.tools import ToolError

        try:
            f = tts.sample(control.reload())
        except (ToolError, ValueError) as e:
            log.error("the narrator sample could not be made: %s", e)
            return self._send(400, str(e).encode("utf-8", "replace"), "text/plain")
        except Exception as e:
            log.error("the narrator sample could not be made: %s", e, exc_info=True)
            return self._send(500, f"{type(e).__name__}: {e}".encode("utf-8", "replace"), "text/plain")
        return self._send(200, f.read_bytes(), "audio/mpeg" if f.suffix == ".mp3" else "audio/wav")
