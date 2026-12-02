"""Local review page: watch each candidate, approve or reject it, edit its hook and cut.

Runs a small web server on this machine only (127.0.0.1). Nothing is posted
anywhere from here; it only edits each clip's clip.json.

This file starts the server and reads each request's address (``serve``). What is done for a request is in
``app/routes`` (by area); the clip data itself is in the files beside this one: ``clips`` (what the page shows),
``edits`` (changes to one clip), ``bin`` (deleting and bringing back) and ``look_preview``. Their names are also
handed on from here, where they used to live (``from clipper.app.review import apply_edit`` still works).
"""

from __future__ import annotations

import json
import logging
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .. import page_source
from .bin import ClipInUse, bin_clip, delete_clip, empty_old_bin, in_bin, restore_clip  # noqa: F401
from .clips import _campaign_issues, _framing, _made_at, all_states, clip_view, current_brief, list_clips, list_ranges, videos_made, wave_peaks  # noqa: F401
from .edits import EDITABLE, RENDERS, TEXT_FIELDS, _apply_edit, apply_edit, clean_box, save_words, set_framing  # noqa: F401
from .look_preview import _preview_lock, look_preview  # noqa: F401
from .routes import ClipRoutes, FileRoutes, OtherRoutes

log = logging.getLogger(__name__)


def code_stamp() -> str:
    """Changes only when the program's code really changes (an update).

    It is made from what the files contain, not from their dates: a file that is merely touched,
    re-saved unchanged or checked out again must not make the page ask for a restart.
    """
    import hashlib

    h = hashlib.sha256()
    package = Path(__file__).resolve().parents[1]  # src/clipper: every part of the program, not only this folder
    for f in sorted(package.rglob("*.py")):
        h.update(f.relative_to(package).as_posix().encode())
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))  # the same code with other line endings is the same code
    return h.hexdigest()[:16]


RUNNING_STAMP = code_stamp()  # the code this running program was started with


class OneAtATimeServer(ThreadingHTTPServer):
    """Refuses to start when the port is already taken.

    The standard server lets a second program listen on the same port on Windows. The browser then
    talks to whichever answers first, usually the older one, which is how a page ends up showing new
    buttons wired to an old program.
    """

    allow_reuse_address = False

    def server_bind(self) -> None:
        import socket

        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def page_html(title: str, has_panel: bool) -> str:
    """The review page as one document (layout, styles and script put together), with the title and whether the controls are shown filled in."""
    from ..core.plain import for_page

    return (page_source()
            .replace("__TITLE__", json.dumps(title).replace("</", "<\\/"))
            .replace("__HAS_PANEL__", "true" if has_panel else "false")
            .replace("__STAMP__", json.dumps(code_stamp()))
            # the table that puts technical faults into plain words (clipper.core.plain), so the page explains every error itself
            .replace("__PLAIN__", json.dumps(for_page()).replace("</", "<\\/")))


def serve(works: list[Path], title: str, port: int = 8765, cfg=None, every_stream: bool = False, open_browser: bool = False) -> int:
    """Serve the review page for one or more stream work folders (all under the same parent).

    With ``cfg`` the page also gets the options panel (watch, versions, finish).
    ``every_stream`` re-reads the list of streams on each request, so streams the
    watcher starts while the page is open show up.
    """
    by_name = {w.name: w for w in works}
    broken_said: set[str] = set()  # damaged clips already reported in the terminal
    control = None
    if cfg is not None:
        from .control import Control

        control = Control(cfg)

    def refresh() -> None:
        if every_stream and cfg is not None:
            from ..pipeline import all_works

            # Add first, then take away what is gone: the list is never empty for another request in between.
            now = {w.name: w for w in all_works(cfg)}
            by_name.update(now)
            for gone in [name for name in list(by_name) if name not in now]:
                by_name.pop(gone, None)

    class Handler(ClipRoutes, FileRoutes, OtherRoutes, BaseHTTPRequestHandler):  # the branches' bodies are in app/routes
        def log_message(self, fmt: str, *args) -> None:  # keep the terminal quiet
            log.debug("review: " + fmt, *args)

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _foreign(self) -> bool:
            """Was this request sent to another name than this computer's own? A web page elsewhere can point its own
            name at 127.0.0.1 and then read this page's answers (its browser thinks it is still talking to that site).
            Such a request names that site as Host; ours names 127.0.0.1 or localhost."""
            host = (self.headers.get("Host") or "").strip().lower()
            name = host.rsplit(":", 1)[0] if host.count(":") == 1 or host.startswith("[") else host
            if name in ("127.0.0.1", "localhost", "[::1]"):
                return False
            self._send(403, b"this page only answers on this computer's own address (127.0.0.1)", "text/plain")
            return True

        def do_GET(self) -> None:
            if self._foreign():
                return
            if self.path == "/api/options" and control:
                return self._send(200, json.dumps({**control.status(), "stamp": RUNNING_STAMP}).encode(), "application/json")
            refresh()
            if self.path == "/":
                return self._send(200, page_html(title, bool(control)).encode("utf-8"), "text/html; charset=utf-8")
            if self.path == "/api/clips":
                return self.get_clips(cfg, control, by_name, broken_said)
            if self.path.split("?")[0] in ("/api/tracker", "/api/tracker.csv") and cfg is not None:
                return self.get_tracker(cfg)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/captions\.(srt|vtt)", self.path.split("?")[0])
            if m and m.group(1) in by_name and cfg is not None:
                return self.get_captions_file(m, cfg, by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/(wave|words)", self.path.split("?")[0])
            if m and m.group(1) in by_name:
                return self.get_wave_or_words(m, cfg, by_name)
            if self.path == "/api/ranges" and cfg is not None:
                return self._send(200, json.dumps(list_ranges(cfg)).encode("utf-8"), "application/json")
            m = re.fullmatch(r"/api/range/([A-Za-z0-9_-]+)/([0-9a-z-]+)/wave", self.path.split("?")[0])
            if m and m.group(1) in by_name:
                return self.get_range_wave(m, cfg, by_name)
            if self.path == "/api/disk" and cfg is not None:
                return self.get_disk(cfg, control)
            m = re.fullmatch(r"/fonts/([A-Za-z0-9_.\-]+\.ttf)", self.path.split("?")[0])
            if m:
                return self.get_font(m)
            if self.path.split("?")[0] == "/api/look/preview" and cfg is not None:
                return self.get_look_preview(cfg, control, by_name)
            m = re.fullmatch(r"/api/look/preview/(open|mid|end)\.jpg", self.path.split("?")[0])
            if m and cfg is not None:
                return self.get_look_preview_picture(m, cfg, control)
            m = re.fullmatch(r"/media/([A-Za-z0-9_-]+)/([0-9a-z]+)/cover\.jpg", self.path.split("?")[0])
            if m and m.group(1) in by_name:
                return self.get_cover(m, by_name)
            return self.get_video(by_name)

        def do_POST(self) -> None:
            # Only this page may give orders: a request sent by some other website carries its own Origin.
            if self._foreign():
                return
            origin = self.headers.get("Origin")
            if origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
                return self._send(403, b"not allowed from another site", "text/plain")
            try:
                if int(self.headers.get("Content-Length", "0") or 0) < 0:
                    raise ValueError
            except ValueError:
                return self._send(400, b"the request's length is not a valid number", "text/plain")
            if int(self.headers.get("Content-Length", "0") or 0) > 30_000_000 and not self.path.startswith(("/api/upload", "/api/brand/upload")):
                return self._send(400, b"that is far more than this page ever sends; refused", "text/plain")
            actions = {"/api/options": "save", "/api/watch/start": "start_watch", "/api/watch/stop": "stop_watch", "/api/watch/clip-now": "clip_now",
                       "/api/finish": "start_finish", "/api/finish/stop": "stop_finish", "/api/ready/open": "open_ready", "/api/run": "start_run", "/api/run/stop": "stop_run", "/api/cut": "start_cut", "/api/range": "start_range", "/api/range/cut": "start_range_cut", "/api/ai/check": "start_ai_check", "/api/ai/local-setup": "start_local_ai",
                       "/api/health/check": "start_full_check", "/api/health/repair": "start_repair", "/api/health/update": "start_update",
                       "/api/setup/install": "setup_install", "/api/setup/signin": "setup_signin", "/api/setup/refresh": "setup_refresh", "/api/setup/finish": "setup_finish",
                       "/api/restart": "restart", "/api/voice/check": "check_voice", "/api/keys/save": "save_key", "/api/clean": "clean_now",
                       "/api/health/doctor": "start_doctor", "/api/redo": "start_redo"}
            if self.path.startswith("/api/brand/upload") and cfg is not None and control:
                return self.post_brand_file(cfg, control)
            if self.path.startswith("/api/upload") and cfg is not None:
                return self.post_video_file(cfg)
            if self.path == "/api/voice/sample" and control:
                return self.post_voice_sample(control)
            if control and self.path in actions:
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
                    name = actions[self.path]
                    result = getattr(control, name)(body) if name in ("save", "start_watch", "start_run", "start_cut", "start_redo", "start_range", "start_range_cut", "clip_now", "start_update", "start_finish", "stop_finish", "setup_install", "setup_signin", "setup_finish", "check_voice", "save_key", "clean_now") else getattr(control, name)()
                except (ValueError, TypeError) as e:
                    return self._send(400, str(e).encode(), "text/plain")
                if isinstance(result, dict) and "watching" in result:
                    result = {**result, "stamp": RUNNING_STAMP}  # the same answer the page gets when it polls
                return self._send(200, json.dumps(result).encode(), "application/json")
            refresh()
            m = re.fullmatch(r"/api/tracker/(add|update|delete|refresh)", self.path)
            if m and cfg is not None:
                return self.post_tracker(m, cfg)
            m = re.fullmatch(r"/api/range/([A-Za-z0-9_-]+)/([0-9a-z]+-[0-9a-z]+)/delete", self.path)
            if m and m.group(1) in by_name:
                return self.post_range_delete(m, control, by_name)
            if self.path == "/api/help" and cfg is not None:
                return self.post_help(cfg, control)
            if self.path in ("/api/words", "/api/words/answers") and cfg is not None:
                return self.post_words(cfg, control)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/captions-import", self.path)
            if m and m.group(1) in by_name and cfg is not None:
                return self.post_captions_import(m, by_name)
            if self.path == "/api/clips/hold-approved":
                return self.post_hold_approved(cfg, by_name)
            if self.path == "/api/clips/delete-rejected":
                return self.post_delete_rejected(by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/(words|render-b)", self.path)
            if m and m.group(1) in by_name and cfg is not None:
                return self.post_words_or_version_b(m, cfg, control, by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/cover", self.path)
            if m and m.group(1) in by_name and cfg is not None:
                return self.post_cover(m, cfg, control, by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/remake-all", self.path)
            if m and m.group(1) in by_name and cfg is not None:
                return self.post_remake_all(m, cfg, control, by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/widen", self.path)
            if m and m.group(1) in by_name and cfg is not None:
                return self.post_widen(m, cfg, control, by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/framing", self.path)
            if m and m.group(1) in by_name and cfg is not None:
                return self.post_framing(m, cfg, control, by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/(delete|clear-error|restore)", self.path)
            if m and m.group(1) in by_name:
                return self.post_delete_or_restore(m, cfg, control, by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)/rewrite", self.path)
            if m and m.group(1) in by_name and cfg is not None:
                return self.post_rewrite(m, cfg, control, by_name)
            m = re.fullmatch(r"/api/clip/([A-Za-z0-9_-]+)/([0-9a-z]+)", self.path)
            if not m or m.group(1) not in by_name:
                return self._send(404, b"not found", "text/plain")
            return self.post_edit(m, cfg, by_name)

    def answered(fn):
        """Whatever goes wrong inside a request, the page gets the reason instead of a dropped connection."""
        def inner(self) -> None:
            try:
                fn(self)
            except (BrokenPipeError, ConnectionError):
                pass  # the browser went away
            except Exception as e:
                log.exception("%s %s failed", self.command, self.path)
                try:
                    # A ValueError is a plain refusal written for a person; anything else is a fault and keeps its name.
                    self._send(400 if isinstance(e, ValueError) else 500, (str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}").encode("utf-8", "replace"), "text/plain")
                except Exception:
                    pass  # the answer had already started; the log has the reason

        return inner

    Handler.do_GET, Handler.do_POST = answered(Handler.do_GET), answered(Handler.do_POST)
    try:
        server = OneAtATimeServer(("127.0.0.1", port), Handler)
    except OSError as e:
        raise ValueError(
            f"the review page cannot start: port {port} is already in use ({e}). It is probably already running in another "
            f"terminal window. Close that one first (Ctrl+C), or start this one on another port:  uv run clipper review --port {port + 1}"
        ) from e
    print(f"Review page: http://127.0.0.1:{port}/   (Ctrl+C to stop)")
    if cfg is not None:
        # Every start, so also after every update: a decision a clip file has lost is put back from the record.
        from ..core.work import restore_decisions

        try:
            back = restore_decisions(cfg.data_dir)
            if back:
                print(f"{back} clip(s) had lost their approved / rejected mark; it was put back from the decisions record.")
        except Exception as e:
            log.error("the decisions record could not be checked: %s", e, exc_info=True)
    if control:
        control.shutdown = server.shutdown
        control.autostart()
    if open_browser:
        import threading
        import webbrowser

        threading.Timer(0.8, lambda: webbrowser.open(f"http://127.0.0.1:{port}/")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if control:
            control.stop_watch()
            control.stop_run()
    return control.exit_code if control else 0
