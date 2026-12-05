"""Jobs started under New clips: analyse a finished stream, download a part for the cutting board, make the person's own clips."""

from __future__ import annotations

import logging
import subprocess
import threading
import sys
import time
from pathlib import Path

from ...config import PROJECT_ROOT
from ...finding.signals import parse_mode

log = logging.getLogger("clipper.app.control")  # the name these lines have always had in the log


class Jobs:
    """The one job at a time under New clips: analysing a finished stream, or making the person's own clips.

    One part of ``Control`` (see ``panel.py``): ``self`` is the Control object."""

    def _not_updating(self) -> None:
        """An update replaces the program's files and then restarts it; work started meanwhile would be cut off."""
        if self.maint["running"] and self.maint.get("name") == "Update":
            raise ValueError("the program is being updated right now and restarts when that is done. Wait for it, then press this again")

    def _captions_first(self) -> None:
        """Stop a job at its first second, with where to go, instead of letting it download the speech model by itself later."""
        from .. import health

        stop = health.captions_blocked(self.cfg)
        if stop:
            raise ValueError(stop)

    # ---- a finished stream ----

    def _new_job(self) -> None:
        """Forget the last job's percentage, so a new job never starts by showing the old one's."""
        self.redo_now = set()  # whichever job starts now, the clips of the last "try again" are no longer being tried
        try:
            self.progress_path.unlink(missing_ok=True)
        except OSError:  # the page is reading it this instant; the new job replaces it within half a second anyway
            pass

    def _progress(self, path: Path, active: bool) -> dict | None:
        from ...core import progress

        return progress.read(path) if active else None

    def running(self) -> bool:
        return self.run_proc is not None and self.run_proc.poll() is None

    def _run_tail(self) -> list[str]:
        if not self.run_seen or not self.run_log_path.exists():
            return []
        with self._lock:
            if self.run_proc is not None and self.run_proc.poll() is not None:
                code, self.run_proc = self.run_proc.returncode, None
                if code != 0:
                    from ...core.hw import describe_exit

                    self.run_problem = f"THE JOB FAILED at {time.strftime('%H:%M:%S')}: {describe_exit(code)}. The lines above it say why."   # any job of New clips: a stream, a piece of your own, a download
                    with self.run_log_path.open("a", encoding="utf-8") as fh:
                        fh.write(self.run_problem + "\n")
                    log.error(self.run_problem)
        return self.run_log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]

    def start_run(self, raw: dict) -> dict:
        from ...core.sources import parse_source

        self._not_updating()
        self._captions_first()

        source = parse_source(str(raw.get("url") or ""))  # a clear ValueError for anything that is not a video link
        top = int(raw.get("top") or 8)
        signals = parse_mode(str(raw.get("signals") or "chat"))
        if not 1 <= top <= 30:
            raise ValueError("the number of clips must be between 1 and 30")
        with self._lock:
            if self.running():
                raise ValueError("a finished stream is already being analysed; wait for it to end")
            self.run_problem, self.run_seen = "", True
            self.run_log_path.parent.mkdir(parents=True, exist_ok=True)
            out = self.run_log_path.open("w", encoding="utf-8")
            out.write(f"{time.strftime('%H:%M:%S')} analysing {source.url}: the best {top} moments, found by {signals}{' + AI reading the speech' if raw.get('ai') else ''}\n")
            out.flush()
            self._new_job()
            self.run_proc = subprocess.Popen(
                [sys.executable, "-u", "-X", "faulthandler", "-c", "from clipper.cli import main; raise SystemExit(main())",
                 "run", source.url, "--top", str(top), "--signals", signals] + (["--ai"] if raw.get("ai") else []),
                stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=str(PROJECT_ROOT),
            )
        return self.status()

    def _start_job(self, cmd: list[str], first_line: str) -> dict:
        self._not_updating()
        with self._lock:
            if self.running():
                raise ValueError("another job is still running in this box; wait for it to end or press Stop")
            self.run_problem, self.run_seen = "", True
            self.run_log_path.parent.mkdir(parents=True, exist_ok=True)
            out = self.run_log_path.open("w", encoding="utf-8")
            out.write(f"{time.strftime('%H:%M:%S')} {first_line}\n")
            out.flush()
            self._new_job()
            self.run_proc = subprocess.Popen(
                [sys.executable, "-u", "-X", "faulthandler", "-c", "from clipper.cli import main; raise SystemExit(main())", *cmd],
                stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=str(PROJECT_ROOT),
            )
        return self.status()

    def start_range(self, raw: dict) -> dict:
        """Download one chosen part of a video for the cutting board (the same as ``clipper range``)."""
        from ...pipeline import MIN_PART_S, parse_clock
        from ...core.sources import parse_source

        source = parse_source(str(raw.get("source") or ""))
        start = parse_clock(raw.get("start") or 0)
        end = None if raw.get("to_end") else parse_clock(raw.get("end") or 0)
        if end is not None:
            if end <= start:
                raise ValueError("the end time must be after the start time")
            if end - start < MIN_PART_S:
                raise ValueError(f"this part is shorter than {MIN_PART_S:g} seconds, too short for a clip")
            if end - start > self.cfg.fetch.max_range_minutes * 60 + 1:
                raise ValueError(f"the cutting board takes at most {self.cfg.fetch.max_range_minutes:g} minutes at a time; choose a shorter part, or do it in two goes")
        cmd = ["range", source.url, "--start", f"{start:g}"] + (["--end", f"{end:g}"] if end is not None else [])
        return self._start_job(cmd, f"downloading the part you chose from {source.url}")

    def start_range_cut(self, raw: dict) -> dict:
        """Make clips from the pieces marked on the cutting board (the same as ``clipper cut --range``)."""
        import re

        self._captions_first()

        from ...pipeline import check_segments
        from ...core.work import read_json

        m = re.fullmatch(r"([A-Za-z0-9_-]+)/([0-9a-z-]+)", str(raw.get("key") or ""))
        folder = self.cfg.data_dir / "work" / m.group(1) / "ranges" / m.group(2) if m else None
        info = read_json(folder / "range.json", {}) if folder else {}
        if not info.get("ready") or not (folder / "range.mp4").exists():
            raise ValueError("this downloaded part is not there any more; download it again")
        if not info.get("url") or not info.get("duration_s"):
            raise ValueError("this downloaded part's notes are damaged; delete it on the cutting board and download it again")
        pieces = check_segments(raw.get("pieces"), float(info["duration_s"]))  # refuse a bad piece now, with its reason
        cmd = ["cut", info["url"], "--range", m.group(2), "--pieces", ",".join(f"{a:g}-{b:g}" for a, b in pieces)]
        cmd += ["--no-part-label"] if raw.get("part_label") is False else []
        return self._start_job(cmd, f"making {len(pieces)} clip(s) from the cutting board")

    AUTO_TRIES = 2  # how often one clip is tried again without anybody pressing anything

    def failed_clips(self, automatic: bool = False) -> list[str]:
        """The clips whose video could not be fetched and that can be tried again, as "<video folder>/<clip>".

        ``automatic``: only those that were not already tried twice by the program itself, from the last two weeks (the
        recording of an older stream has usually left the site)."""
        from ...core.work import clip_dirs, done, read_json
        from ...pipeline import all_works

        keys: list[str] = []
        for work in all_works(self.cfg):
            for d in clip_dirs(work):
                state = read_json(d / "clip.json", {})
                if not state.get("error") or state.get("status") in ("rejected", "deleted") or not state.get("vod_url") or done(d / "source.mp4"):
                    continue
                if automatic:
                    try:
                        old = time.time() - (d / "clip.json").stat().st_mtime > 14 * 86400
                    except OSError:
                        old = True
                    if old or self._auto_tries(state) >= self.AUTO_TRIES:
                        continue
                keys.append(f"{work.name}/{d.name}")
        return keys

    @staticmethod
    def _auto_tries(state: dict) -> int:
        """How often this version of the program has tried the clip by itself. Tries made by an older version do not count:
        an update is the very thing that can make the download work (a newer tool, another picture quality)."""
        from .. import review

        return int(state.get("auto_retries") or 0) if state.get("auto_retries_by") == review.RUNNING_STAMP else 0

    def retry_failed(self) -> int:
        """Try again, without a press, the clips whose download failed. Returns how many were started.

        Called a little after the program starts (so also right after an update) and after a Repair that ended well. Nothing
        is started while another job runs, while something the program needs is missing, or before captions are set up; a
        clip is tried at most twice this way by one version of the program, so a stream that has left the site is not asked
        for at every start, and a new version gets its own two tries."""
        from .. import health, review
        from ...core.work import read_json, update_clip

        if self.running() or self.finishing or self.maint["running"]:
            return 0
        if health.captions_blocked(self.cfg) or any(i["state"] == "bad" for i in health.quick_checks(self.cfg) if i["id"] in ("ffmpeg", "TwitchDownloaderCLI")):
            return 0
        keys = self.failed_clips(automatic=True)[:40]
        if not keys:
            return 0
        for key in keys:
            path = self.cfg.data_dir / "work" / key.split("/")[0] / "clips" / key.split("/")[1] / "clip.json"
            update_clip(path, {"auto_retries": self._auto_tries(read_json(path, {})) + 1, "auto_retries_by": review.RUNNING_STAMP})
        log.info("%d clip(s) whose video could not be fetched are tried again by the program itself", len(keys))
        self.start_redo({"keys": keys})
        return len(keys)

    def _retry_soon(self, seconds: float) -> None:
        def go() -> None:
            try:
                self.retry_failed()
            except Exception as e:  # never a reason for the program not to open; said, and the button on the page still works
                log.error("the clips that failed could not be tried again by themselves: %s", e, exc_info=not isinstance(e, ValueError))

        timer = threading.Timer(seconds, go)
        timer.daemon = True
        timer.start()

    def start_redo(self, raw: dict) -> dict:
        """Make again the drafts of clips that could not be made (the same as ``clipper redo``)."""
        import re

        self._captions_first()
        keys = [str(k) for k in (raw.get("keys") or []) if isinstance(k, str)][:300]
        if not keys or not all(re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_-]+", k) for k in keys):
            raise ValueError("No clip was named to try again.")
        keys = list(dict.fromkeys(keys))
        self._not_updating()
        with self._lock:
            busy = self.running()
            if busy:
                # Another job is working (very often the one that tries other failed clips again): the clip waits for its
                # turn. It used to be refused with "another job is still running", for every press but the first.
                new = [k for k in keys if k not in self.redo_now and k not in self.redo_waiting]
                self.redo_waiting += new
                waiting = len(self.redo_waiting)
        if busy:
            if new:
                log.info("%d clip(s) wait to be tried again when the job that is running now ends: %s", len(new), ", ".join(new[:6]) + (" ..." if len(new) > 6 else ""))
                self._redo_when_free()
            return {**self.status(), "queued": len(new), "queued_already": len(keys) - len(new), "redo_waiting": waiting}
        result = self._start_job(["redo", *keys], f"trying {len(keys)} clip(s) again: {', '.join(keys[:6])}{' ...' if len(keys) > 6 else ''}")
        self.redo_now = set(keys)
        return result

    def _redo_next(self) -> int:
        """Start the clips that waited for their turn. Returns how many were started (0 while a job still runs)."""
        from ...core.work import done, read_json

        with self._lock:
            if self.running() or (self.maint["running"] and self.maint.get("name") == "Update"):
                return 0
            keys, self.redo_waiting = self.redo_waiting, []
        # The job that has just ended may have made some of them already, and a clip may have been rejected meanwhile.
        still = []
        for key in keys:
            d = self.cfg.data_dir / "work" / key.split("/")[0] / "clips" / key.split("/")[1]
            state = read_json(d / "clip.json", {})
            if state and state.get("status") not in ("rejected", "deleted") and (state.get("error") or not done(d / "source.mp4")):
                still.append(key)
        if not still:
            return 0
        try:
            self.start_redo({"keys": still})
        except Exception as e:  # said on the page and in the log; the Try again button still works
            self.run_problem = f"THE CLIPS THAT WAITED TO BE TRIED AGAIN COULD NOT BE STARTED at {time.strftime('%H:%M:%S')}: {e}"
            self.run_seen = True
            log.error(self.run_problem, exc_info=not isinstance(e, ValueError))
            return 0
        return len(still)

    def _redo_when_free(self) -> None:
        """Wait, in the background, for the running job to end, then start the clips that wait."""
        with self._lock:
            if self._redo_waiter:
                return
            self._redo_waiter = True

        def go() -> None:
            try:
                while self.redo_waiting:
                    time.sleep(2)
                    self._redo_next()
            finally:
                self._redo_waiter = False

        threading.Thread(target=go, daemon=True, name="redo-when-free").start()

    def start_cut(self, raw: dict) -> dict:
        """Make clips from a range the person chose (the same as ``clipper cut``), as the one finished-stream job."""
        from ...pipeline import parse_clock, split_range
        from ...core.sources import parse_source

        self._not_updating()
        self._captions_first()
        source = parse_source(str(raw.get("source") or ""))
        if raw.get("ranges"):
            # Several separate stretches picked from the transcript or from a chatbot's answers: each its own clip.
            from ...pipeline import MAX_PART_S, MIN_PART_S

            pairs = []
            for item in raw["ranges"]:
                try:
                    a, b = float(item[0]), float(item[1])
                except (TypeError, ValueError, IndexError):
                    raise ValueError("each stretch needs a start and an end") from None
                if not MIN_PART_S - 0.05 <= b - a <= MAX_PART_S + 0.05:
                    raise ValueError(f"a stretch is {b - a:.0f} seconds long; a clip is {MIN_PART_S:g} to {MAX_PART_S:.0f} seconds")
                pairs.append(f"{a:g}-{b:g}")
            if len(pairs) > 30:
                raise ValueError("at most 30 clips at a time")
            return self._start_job(["cut", source.url, "--ranges", ",".join(pairs)], f"making {len(pairs)} clip(s) you picked from {source.url}")
        start = parse_clock(raw.get("start") or 0)
        end = None if raw.get("to_end") else parse_clock(raw.get("end") or 0)
        if end is not None and end <= start:
            raise ValueError("the end time must be after the start time")
        parts = int(raw.get("parts") or 1)
        part_s = float(raw.get("part_seconds")) if raw.get("part_seconds") else None
        if end is not None:
            split_range(start, end, parts, part_s)  # refuse an impossible split now, with its reason, not in the log later
        cmd = ["cut", source.url, "--start", f"{start:g}", "--parts", str(parts)]
        cmd += ["--end", f"{end:g}"] if end is not None else []
        cmd += ["--part-seconds", f"{part_s:g}"] if part_s else []
        cmd += ["--no-part-label"] if raw.get("part_label") is False else []
        with self._lock:
            if self.running():
                raise ValueError("another job is still running in this box; wait for it to end or press Stop")
            self.run_problem, self.run_seen = "", True
            self.run_log_path.parent.mkdir(parents=True, exist_ok=True)
            out = self.run_log_path.open("w", encoding="utf-8")
            out.write(f"{time.strftime('%H:%M:%S')} making your own clip(s) from {source.url}\n")
            out.flush()
            self._new_job()
            self.run_proc = subprocess.Popen(
                [sys.executable, "-u", "-X", "faulthandler", "-c", "from clipper.cli import main; raise SystemExit(main())", *cmd],
                stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=str(PROJECT_ROOT),
            )
        return self.status()

    def stop_run(self) -> dict:
        with self._lock:
            if self.running():
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/PID", str(self.run_proc.pid), "/T", "/F"], capture_output=True)
                else:
                    self.run_proc.terminate()
                self.run_proc = None  # stopped on purpose: not a failure to report
                waited, self.redo_waiting = len(self.redo_waiting), []  # Stop means stop: nothing starts by itself after it
                with self.run_log_path.open("a", encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%H:%M:%S')} stopped" + (f"; {waited} clip(s) that waited to be tried again were not started" if waited else "") + "\n")
        return self.status()
