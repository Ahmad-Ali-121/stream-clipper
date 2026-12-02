"""The green button: making the videos of approved clips, stopping that, and opening the folder they land in."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import threading
import time

from ...config import PROJECT_ROOT

log = logging.getLogger("clipper.app.control")  # the name these lines have always had in the log


class MakingVideos:
    """"Make videos": rendering the approved clips in the background, stopping it, opening the folder.

    One part of ``Control`` (see ``panel.py``): ``self`` is the Control object."""

    # ---- finish ----

    def start_finish(self, raw: dict | None = None) -> dict:
        """Make the videos of every approved clip, or of one (``only``: "work folder/clip id", from that clip's own button)."""
        self._not_updating()
        only = None
        if (raw or {}).get("only"):
            m = re.fullmatch(r"([A-Za-z0-9_-]+)/([0-9a-z]+)", str(raw["only"]))
            if not m:
                raise ValueError("that is not a clip of this program")
            only = (m.group(1), m.group(2))
            from ...core.work import read_json

            if read_json(self.cfg.data_dir / "work" / only[0] / "clips" / only[1] / "clip.json", {}).get("status") != "approved":
                raise ValueError("approve this clip first; only approved clips are made into videos")
        with self._lock:
            if self.finishing:
                raise ValueError("videos are already being made; wait for that to end, or press Stop")
            self.finishing = True
            self.finish_stopping = ""
            self.finish_left = 0
            self.finish_stop.clear()
            self.finish_lines = [f"{time.strftime('%H:%M:%S')} " + ("making the videos of one clip..." if only else "rendering approved clips...")]
        threading.Thread(target=self._finish, args=(only,), daemon=True, name="finish").start()
        return self.status()

    def stop_finish(self, raw: dict | None = None) -> dict:
        """Stop making videos: "after" lets the clip being made finish first, "now" ends it in the middle."""
        how = str((raw or {}).get("how") or "")
        if how not in ("after", "now"):
            raise ValueError("say how to stop: after this video, or now")
        with self._lock:
            if not self.finishing:
                raise ValueError("no videos are being made right now")
            if self.finish_stopping != how and self.finish_stopping != "now":
                self.finish_lines.append(f"{time.strftime('%H:%M:%S')} " + ("you pressed Stop: ending now, in the middle of this clip"
                                                                           if how == "now" else "you pressed Stop: this clip is finished first, then it ends"))
                self.finish_stopping = how
            if how == "now":
                self.finish_stop.set()
        return self.status()

    def open_ready(self) -> dict:
        """Show the folder with the finished videos (today's, when there is one) in the file manager."""
        root = self.cfg.data_dir / "ready"
        day = root / time.strftime("%Y-%m-%d")
        folder = day if day.is_dir() else root
        if not folder.is_dir():
            raise ValueError(f"no videos have been made yet, so the folder {root} does not exist")
        try:
            if sys.platform == "win32":
                os.startfile(str(folder))  # noqa: S606 - the program's own folder, on the user's own PC
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)], stdin=subprocess.DEVNULL)
        except OSError as e:
            raise ValueError(f"the folder could not be opened ({e}). It is here: {folder}") from e
        return {"folder": str(folder)}

    def _finish(self, only: tuple[str, str] | None = None) -> None:
        from ...core import tools
        from ...pipeline import stage_finish

        try:
            problems: list[str] = []
            left: list[str] = []
            self.finish_progress = {"done": 0, "total": 0, "now": ""}
            tools.stop_on(self.finish_stop)  # "Stop now" ends the video tool this thread is waiting for

            from ...core import progress as report

            report.begin([("draft", "Making the videos", 1)], path=self.finish_progress_path)
            report.stage("draft")

            def progress(done: int, total: int, now: str) -> None:
                self.finish_progress = {"done": done, "total": total, "now": now}
                if done >= total:  # between clips the bar is moved by the work itself, step by step (see stage_finish)
                    report.finish()

            cfg = self.reload()
            brief = str(PROJECT_ROOT / "briefs" / f"{cfg.render.campaign}.yaml") if cfg.render.campaign else None
            results = stage_finish(cfg, brief_path=brief, problems=problems, progress=progress, only=only,
                                   stop=lambda: bool(self.finish_stopping), left=left)
            self.finish_lines += [f"READY {video}" if ok else f"NOT MADE to the campaign's rules: {video} (see its text file for what to fix)"
                                  for video, ok in results]
            self.finish_lines += [f"NOT MADE {p}" for p in problems]
            if self.finish_stopping == "after" and not left:
                self.finish_stopping = ""  # the clip it was to stop after was the last one: everything was made, nothing was cut short
            if self.finish_stopping:
                self.finish_left = len(left)
                self.finish_lines += [f"left for later (still approved): {name}" for name in left]
                self.finish_lines.append(f"{time.strftime('%H:%M:%S')} stopped by you: {len(results)} file(s) made in {self.cfg.data_dir / 'ready'}, "
                                         f"{len(left)} clip(s) left approved for next time")
            else:
                self.finish_lines.append(f"{time.strftime('%H:%M:%S')} done: {len(results)} file(s) in {self.cfg.data_dir / 'ready'}")
        except Exception as e:  # shown on the page instead of killing the server
            import traceback

            log.exception("finish failed")
            self.finish_lines += [f"FAILED: {type(e).__name__}: {e}"] + traceback.format_exc().splitlines()
        finally:
            tools.stop_on(None)
            self.finishing = False
