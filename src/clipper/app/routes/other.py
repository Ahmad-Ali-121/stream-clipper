"""The rest of what the page asks for: the tracker of posted videos, the cutting board's parts, disk space, help, and what is said in a video."""

from __future__ import annotations

import json
import logging

from ...core.work import FileInUse, remove
from ..clips import wave_peaks

log = logging.getLogger("clipper.app.review")  # the name these lines have always had in the log


class OtherRoutes:
    """The remaining branches of the review page's request handler (see ``review.serve``).

    Each method is one branch of ``do_GET`` or ``do_POST``, moved here as it was. ``self`` is the request handler;
    what the branch needs of the running page (settings, controls, the videos by name) is handed to it."""

    def get_tracker(self, cfg):
        """GET /api/tracker and /api/tracker.csv: the list of posted videos."""
        from ...posting import tracker

        rows = tracker.load(cfg.data_dir)
        if self.path.startswith("/api/tracker.csv"):
            self.send_response(200)
            body = tracker.to_csv(rows).encode("utf-8-sig")
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="stream-clipper-tracker.csv"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        data = {"rows": rows, "totals": tracker.totals(rows), "platforms": tracker.PLATFORMS, "statuses": tracker.STATUSES}
        return self._send(200, json.dumps(data).encode("utf-8"), "application/json")

    def get_range_wave(self, m, cfg, by_name):
        """GET /api/range/<video>/<part>/wave: the sound wave of a part on the cutting board."""
        d = by_name[m.group(1)] / "ranges" / m.group(2)
        if not (d / "range.mp4").exists():
            return self._send(404, b"this downloaded part is not there any more", "text/plain")
        try:
            data = wave_peaks(d, cfg, bins=1200, name="range.mp4")
        except Exception as e:
            log.error("downloaded part %s: its sound could not be read: %s", d.name, e, exc_info=True)
            return self._send(500, str(e).encode(), "text/plain")
        return self._send(200, json.dumps(data).encode(), "application/json")

    def get_disk(self, cfg, control):
        """GET /api/disk: how much room the clips take."""
        from ...pipeline import disk_use

        use = control.cfg if control else cfg
        return self._send(200, json.dumps({**disk_use(use), "bin_days": use.cleanup.bin_days}).encode(), "application/json")

    def post_tracker(self, m, cfg):
        """POST /api/tracker/add, update, delete or refresh: the list of posted videos."""
        from ...posting import tracker

        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
            if m.group(1) == "add":
                result = tracker.add(cfg.data_dir, body, allow_duplicate=bool(body.get("allow_duplicate")))
            elif m.group(1) == "update":
                result = tracker.update(cfg.data_dir, str(body.get("id")), body.get("changes") or {})
            elif m.group(1) == "delete":
                result = {"deleted": tracker.delete(cfg.data_dir, str(body.get("id")))}
            else:
                result = tracker.refresh_views(cfg.data_dir, cfg)
        except KeyError as e:
            return self._send(404, str(e).encode(), "text/plain")
        except (ValueError, TypeError) as e:
            return self._send(400, str(e).encode(), "text/plain")
        return self._send(200, json.dumps(result).encode("utf-8"), "application/json")

    def post_range_delete(self, m, control, by_name):
        """POST /api/range/<video>/<part>/delete: remove a part from the cutting board."""
        import shutil

        d = by_name[m.group(1)] / "ranges" / m.group(2)
        if control and control.running():
            return self._send(400, b"a job is still running; wait for it to end, then delete this download", "text/plain")
        mb = sum(f.stat().st_size for f in d.glob("*") if f.is_file()) / 1e6 if d.is_dir() else 0
        try:
            remove(d / "range.mp4", wait_s=3)  # the video first: if it is in use, the notes stay and it is still listed
        except FileInUse:
            return self._send(400, b"this download is in use right now (its video is still open on the page, or a job is cutting "
                                   b"from it). Reload the page or wait, then delete it again", "text/plain")
        try:
            shutil.rmtree(d)
        except FileNotFoundError:
            pass
        except OSError as e:
            # Said, not swallowed: the video is gone but something beside it is held by another program
            log.error("the downloaded part %s/%s could not be removed completely: %s", m.group(1), m.group(2), e)
            return self._send(400, f"The video of this download was deleted, but its folder could not be removed completely ({type(e).__name__}: {str(e)[:160]}). "
                                   "Close anything that has its files open, then delete it again.".encode(), "text/plain")
        log.info("deleted the downloaded part %s/%s, %.0f MB freed", m.group(1), m.group(2), mb)
        return self._send(200, json.dumps({"deleted": 1, "mb": round(mb)}).encode(), "application/json")

    def post_help(self, cfg, control):
        """POST /api/help: a question for the help assistant."""
        from .. import help as help_mod

        body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 400_000)) or b"{}")
        result = help_mod.answer(control.cfg if control else cfg, body.get("question"), body.get("history"), body.get("targets"), body.get("state"))
        return self._send(200, json.dumps(result).encode("utf-8"), "application/json")

    def post_words(self, cfg, control):
        """POST /api/words and /api/words/answers: what is said in a video, and a chatbot's picks from it."""
        from ...video import words as words_mod

        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        use = control.cfg if control else cfg
        if self.path == "/api/words/answers":
            return self._send(200, json.dumps(words_mod.parse_answers(str(body.get("text") or ""), float(body.get("duration_s") or 0))).encode("utf-8"), "application/json")
        from ...core.sources import parse_source

        parse_source(str(body.get("url") or ""))  # a plain refusal for anything that is not a video
        data = words_mod.video_lines(str(body.get("url")), use)
        data["parts"] = words_mod.chatbot_parts(data["lines"], data["title"])
        return self._send(200, json.dumps(data).encode("utf-8"), "application/json")
