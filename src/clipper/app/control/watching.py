"""Watching live channels from the page: start, stop, "clip the last seconds", and noticing a watcher that died."""

from __future__ import annotations

import logging
import subprocess
import sys
import time

from ...config import PROJECT_ROOT
from .options import clean_options
from .settings import save_local

log = logging.getLogger("clipper.app.control")  # the name these lines have always had in the log


class Watching:
    """Watching live channels: the watcher is ``clipper watch`` run as a program of its own.

    One part of ``Control`` (see ``panel.py``): ``self`` is the Control object."""

    def autostart(self) -> None:
        """When the program opens: start watching the saved list by itself, if that was asked for, or if watching was stopped for an update."""
        cfg = self.cfg
        marker = cfg.data_dir / "resume-watch.json"
        resume = False
        try:
            # only a fresh note counts: one left by an update that never came back must not start a watch days later
            resume = marker.exists() and time.time() - marker.stat().st_mtime < 3600
            marker.unlink(missing_ok=True)
        except OSError as e:
            log.warning("the note to start watching again after the update could not be read (%s)", e)
        self._retry_soon(45)   # clips whose download failed are tried again by themselves, once the program has settled
        if (cfg.watch.autostart or resume) and cfg.watch.channels and not self.watching():
            try:
                self.start_watch({})
                log.info("watching started %s (%s): each creator is clipped whenever they go live",
                         "again after the update" if resume else "by itself", ", ".join(cfg.watch.channels))
            except Exception as e:  # shown on the page; the page itself must still open
                self.watch_problem = f"WATCHING COULD NOT START BY ITSELF: {e}"
                log.error("%s", self.watch_problem)

    # ---- watcher ----

    def watching(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _notice_death(self) -> None:
        """A watcher that ended without Stop being pressed is an error: say so in its log and on the page."""
        with self._lock:
            if self.proc is None or self.proc.poll() is None:
                return
            from ...core.hw import describe_exit

            code = self.proc.returncode
            self.proc = None
            self.watch_problem = f"THE WATCHER STOPPED BY ITSELF at {time.strftime('%H:%M:%S')}: {describe_exit(code)}. The lines above it say why."
            self._sweep_live_copies()  # it may have died without the chance to remove the copy of the live feed it kept
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(self.watch_problem + "\n")
            log.error(self.watch_problem)

    def _sweep_live_copies(self) -> None:
        """Remove copies of a live feed whose watcher is no longer running (see ``buffer.sweep``)."""
        from ...streams import buffer

        try:
            buffer.sweep(self.cfg.data_dir)
        except Exception as e:  # tidying up must never take the page down
            log.warning("leftover copies of a live feed could not be removed: %s", e)

    def start_watch(self, raw: dict) -> dict:
        self._not_updating()
        self._captions_first()
        opts = clean_options({k: raw[k] for k in ("mode", "channels") if k in raw})
        names = opts.get("watch", {}).get("channels") or list(self.cfg.watch.channels)
        if not names:
            raise ValueError("Type at least one channel name first.")
        save_local(opts)
        cfg = self.reload()
        with self._lock:
            if self.watching():
                raise ValueError("already watching; stop it first")
            self.watch_problem, self.watch_seen = "", True
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            out = self.log_path.open("w", encoding="utf-8")
            out.write(f"{time.strftime('%H:%M:%S')} starting: {' '.join(names)} ({cfg.watch.mode})\n")
            out.flush()
            self.proc = subprocess.Popen(
                # -u: unbuffered, so every line reaches the log the moment it is printed.
                [sys.executable, "-u", "-X", "faulthandler", "-c", "from clipper.cli import main; raise SystemExit(main())", "watch", *names, "--mode", cfg.watch.mode],
                stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=str(PROJECT_ROOT),
            )
        return self.status()

    def clip_now(self, raw: dict) -> dict:
        """A person pressed "clip the last N seconds": pass it to the watcher, which cuts it from what it is recording."""
        from ...streams.watch import ask_clip_now

        if not self.watching():
            raise ValueError("nothing is being watched right now, so there is no live stream to clip. Press Start watching first")
        ask_clip_now(self.cfg.data_dir, float(raw.get("seconds") or 30))
        return self.status()

    def stop_watch(self) -> dict:
        with self._lock:
            if self.watching():
                if sys.platform == "win32":
                    # The watcher has children of its own (FFmpeg reading the live feed); end the whole tree.
                    subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
                else:
                    self.proc.terminate()
                try:
                    self.proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                self.proc = None  # stopped on purpose: not a death to report
                # Ended at once, the watcher had no chance to tidy up: the copy of the live feed it kept for an
                # unrecorded stream, and its note of what is live, are removed here.
                from ...streams import watch

                self._sweep_live_copies()
                try:
                    (self.cfg.data_dir / watch.LIVE_FILE).unlink(missing_ok=True)
                except OSError as e:
                    log.warning("tidying up after the watcher: %s", e)
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%H:%M:%S')} stopped\n")
        return self.status()
