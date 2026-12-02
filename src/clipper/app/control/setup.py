"""Set up and upkeep: the setup check, the step-by-step guide, the captions report, repair, update and restart."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from ...config import PROJECT_ROOT

log = logging.getLogger("clipper.app.control")  # the name these lines have always had in the log


class SetupAndUpdate:
    """Is this computer ready: the setup check, the step-by-step guide, repair, update and restart.

    One part of ``Control`` (see ``panel.py``): ``self`` is the Control object."""

    def start_doctor(self) -> dict:
        """The captions report: describe this computer and try the speech model several ways, with the lines shown under Setup check."""
        from .. import health

        if not health.speech_model_there(self.cfg):
            raise ValueError(health.NEED_CAPTIONS)

        def work(say) -> None:
            code = self._run_logged([sys.executable, "-u", "-c", "from clipper.cli import main; raise SystemExit(main())", "doctor"], say, str(PROJECT_ROOT))
            say("Copy the lines above when you ask for help." if code else "The usual way works on this computer.")

        return self._maintain("Captions report", work)

    # ---- is this computer ready? ----

    def _health_status(self) -> dict:
        from .. import health
        from ...core.work import read_json

        try:
            items = health.quick_checks(self.cfg)
        except Exception as e:  # the check list must never take the page down with it
            log.exception("the setup check failed")
            items = [{"id": "check", "name": "The setup check itself", "state": "bad", "detail": str(e), "fix": "Report this line."}]
        saved = read_json(self.cfg.data_dir / "health.json", {}) or {}
        stale = time.time() - float(saved.get("checked_at") or 0) > 24 * 3600
        # Once per session, when the last check is more than a day old. Never on a computer where the speech model has
        # not been tried at all: the first try downloads it (about 1.6 GB), and a download that size waits for the
        # person's own press on the Set up page.
        if stale and saved.get("speech") and health.speech_model_there(self.cfg) and not self.health_started and not self.maint["running"]:
            self.health_started = True
            self.start_full_check()
        # GitHub is asked at the start and then every half hour, so the Update button appears by itself soon after a
        # new version is published. It used to be asked once a day, with the full check.
        if time.time() - self.update_asked > 1800 and not self.maint["running"]:
            self.update_asked = time.time()

            def ask() -> None:
                from .. import health as h

                try:
                    state = h.check_update(self.cfg)
                    if state.get("behind"):
                        log.info("a newer version is on GitHub: %s change(s) behind%s", state["behind"], f" ({state['why']})" if state.get("why") else "")
                    # "Update by itself when the program starts" (off unless switched on): only in the first minutes after the start,
                    # once per run, and never while a job that an update would cut off is running.
                    if (state.get("can") and self.cfg.update.auto and not getattr(self, "auto_updated", False)
                            and time.time() - self.began < 600 and not self.running() and not self.finishing and not self.maint["running"]):
                        self.auto_updated = True
                        log.info("a newer version is taken by itself, as switched on under Settings (Update by itself)")
                        self.start_update({"stop_watching": True})
                except Exception as e:
                    log.error("GitHub could not be asked for a newer version: %s", e, exc_info=True)

            threading.Thread(target=ask, daemon=True).start()
        if time.time() - getattr(self, "cleaned_at", 0.0) > 6 * 3600 and not self.maint["running"] and not self.running() and not self.finishing:
            self.cleaned_at = time.time()

            def clear() -> None:
                from ...pipeline import auto_clean

                try:
                    auto_clean(self.cfg)
                except Exception as e:
                    log.error("old downloads could not be cleared: %s", e, exc_info=True)

            threading.Thread(target=clear, daemon=True, name="auto-clean").start()
        upd = saved.get("update") or {}
        return {"items": items, "summary": health.summary(items), "maint": {**self.maint, "lines": self.maint["lines"][-200:]},
                "can_update": bool(upd.get("can")), "behind": int(upd.get("behind") or 0), "launcher": bool(os.environ.get("CLIPPER_LAUNCHER")),
                "auto_update": bool(self.cfg.update.auto)}

    # ---- the step-by-step setup guide ----

    def _setup_status(self, items: list[dict]) -> dict:
        from ...writing import localai
        from .. import setupguide

        try:
            return setupguide.status(self.cfg, items, localai.status(self.cfg))
        except Exception as e:  # the guide must never take the page down with it
            log.exception("the setup guide could not be worked out")
            return {"steps": [], "finished": True, "skipped": [], "required_left": [], "data_dir": str(self.cfg.data_dir), "problem": f"{type(e).__name__}: {e}"}

    def setup_install(self, raw: dict) -> dict:
        """Install one thing the guide offers. Each is a press of the person's own; sizes are shown on the page first."""
        from .. import setupguide

        what = str((raw or {}).get("what") or "")
        if what == "tools":
            return self.start_repair()
        if what == "speech":
            return self.start_full_check()
        if what == "localai":
            return self.start_local_ai()
        steps = setupguide.install_commands(what)   # a clear ValueError for anything else
        names = {"claude": "Install Claude Code", "node": "Install Node.js", "codex": "Install the ChatGPT tool"}

        def work(say) -> None:
            for n, (text, cmd) in enumerate(steps, 1):
                say.step(n, len(steps), text)
                code = self._run_logged(cmd, say, str(Path.home()))
                if code != 0:
                    raise ValueError(f"{text} ended with exit code {code}; the lines above say why. Check the internet connection and press the button again")
            setupguide.forget()
            setupguide.see_new_tools()
            say("installed. " + ("Press Sign in next." if what in ("claude", "codex") else "Press the next button."))

        return self._maintain(names[what], work)

    def setup_signin(self, raw: dict) -> dict:
        """Open a tool's own sign-in window. Nothing about the account is read here: afterwards the tool is asked yes or no."""
        from .. import setupguide

        setupguide.open_signin(str((raw or {}).get("what") or ""))
        return self.status()

    def setup_refresh(self) -> dict:
        from ...writing import localai
        from .. import setupguide
        from ...video import thumbs

        setupguide._tools(fresh=True)   # asked now, so what "Checked again" shows is the answer and not the one from before
        localai.status(self.cfg, fresh=True)
        thumbs.codex_status(fresh=True)
        return self.status()

    def setup_finish(self, raw: dict) -> dict:
        from .. import setupguide

        skipped = (raw or {}).get("skipped")
        setupguide.finish(self.cfg, skipped if isinstance(skipped, list) else None)
        return self.status()

    def _maintain(self, name: str, work) -> dict:
        with self._lock:
            if self.maint["running"]:
                raise ValueError(f"'{self.maint['name']}' is still running; wait for it to finish")
            self.maint = {"name": name, "running": True, "lines": [f"{time.strftime('%H:%M:%S')} {name} started"], "step": None}

        def say(line: str) -> None:
            self.maint["lines"].append(line)

        def step(index: int, count: int, text: str) -> None:  # step number (from 1) of how many, and what it is
            self.maint["step"] = [index, count, text]
            say(f"step {index} of {count}: {text}")

        say.step = step

        def run() -> None:
            try:
                work(say)
                self.maint["lines"].append(f"{time.strftime('%H:%M:%S')} {name} finished")
            except Exception as e:
                import traceback

                log.exception("%s failed", name)
                self.maint["lines"] += [f"FAILED: {name}: {type(e).__name__}: {e}"] + traceback.format_exc().splitlines()
            finally:
                self.maint["running"] = False

        threading.Thread(target=run, daemon=True, name=name).start()
        return self.status()

    @staticmethod
    def _run_logged(cmd: list[str], say, cwd: str, quiet_s: float = 1800, limit_s: float = 4 * 3600) -> int:
        """Run a command, passing every line it prints to ``say``. Returns its exit code.

        An installer that waits for an answer nobody can give (a prompt in a window that is not shown) would hold
        the one maintenance slot until the program is restarted. So a command that prints nothing for ``quiet_s``,
        or runs longer than ``limit_s``, is ended with everything it started, and that is said."""
        from ...core import tools

        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                text=True, errors="replace")
        tools._own_group(proc)
        began = heard = time.monotonic()
        ended: list[str] = []
        done = threading.Event()

        def guard() -> None:
            while not done.wait(5):
                now = time.monotonic()
                if now - heard > quiet_s or now - began > limit_s:
                    ended.append(f"it printed nothing for {quiet_s / 60:.0f} minutes" if now - heard > quiet_s else f"it ran longer than {limit_s / 3600:.0f} hours")
                    tools.kill_tree(proc)
                    return

        threading.Thread(target=guard, daemon=True, name="maint-guard").start()
        try:
            for line in proc.stdout:
                heard = time.monotonic()
                if line.strip():
                    say(line.rstrip())
            code = proc.wait()
        finally:
            done.set()
        if ended:
            say(f"ENDED BY THE PROGRAM: {ended[0]}, so it was most likely waiting for something. Nothing was left running.")
            return code or 1
        tools._end_group(proc, kill=False)
        return code

    def start_full_check(self) -> dict:
        from .. import health

        def work(say) -> None:
            say.step(1, 2, "loading the speech model in a separate process (the slow part)")
            health.full_check(self.reload(), step=lambda text: say.step(2, 2, text))

        return self._maintain("Full check", work)

    def start_repair(self) -> dict:
        """Run the setup step again: it downloads whatever is missing and leaves the rest alone."""
        def work(say) -> None:
            if sys.platform != "win32":
                raise ValueError("Repair runs setup.ps1, which is for Windows")
            code = self._run_logged(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PROJECT_ROOT / "setup.ps1"),
                                     "-DataDir", str(self.cfg.data_dir), "-NoShortcut"], say, str(PROJECT_ROOT))
            if code != 0:
                raise ValueError(f"the setup step ended with exit code {code}; the lines above say why")
            self._retry_soon(3)   # what could not be made while something was missing is tried again, by itself

        return self._maintain("Repair", work)

    RESUME = "resume-watch.json"  # in the data folder: "watching was stopped for an update; start it again when the program is back"

    def start_update(self, raw: dict | None = None) -> dict:
        """Take the newest version from GitHub (fast-forward only), install what it needs, fetch the tools it needs, and restart
        if the launcher can. One press does all of it.

        Watching does not have to be stopped by hand first: with ``stop_watching`` (the page asks the person once) the watch is
        stopped here, and started again when the program is back. Finding moments and making videos are not cut off: for
        those the update waits to be asked again."""
        from .. import health
        from ...core.work import write_json

        if self.running() or self.finishing:
            raise ValueError("a job is still running (finding moments, making clips, or making videos). An update restarts the program, which would cut "
                             "that work off. Wait for it to end or stop it, then update")
        resume = self.watching()
        if resume and not (raw or {}).get("stop_watching"):
            raise ValueError("WATCHING IS ON. Update needs to stop watching for a few minutes and starts it again afterwards. Press Update again and say yes to that")
        marker = self.cfg.data_dir / self.RESUME

        def watch_again(say) -> None:
            marker.unlink(missing_ok=True)
            try:
                self.start_watch({})
                say("watching was started again.")
            except Exception as e:
                say(f"WATCHING COULD NOT BE STARTED AGAIN: {e}. Open Live channels and press Start watching.")

        def work(say) -> None:
            if resume:
                say("watching is stopped for the update; it is started again afterwards")
                write_json(marker, {"at": time.time()})   # written first: if the program is closed half-way, the next start still resumes
                self.stop_watch()
            restarting = False
            try:
                restarting = update(say)
            finally:
                if resume and not restarting:
                    watch_again(say)

        def update(say) -> bool:
            say.step(1, 5, "asking GitHub what is new")
            state = health.update_state(fetch=True)
            if not state["can"]:
                # Not a failure: there is simply nothing to do, or this copy must not be changed. Say so plainly.
                say("No update was made: " + (state["why"] or "this copy is already the newest version") + ".")
                health.full_check(self.reload(), speech=health.speech_model_there(self.cfg))
                return False
            say(f"{state['behind']} change(s) to take from GitHub")
            for n, cmd in enumerate((["git", "merge", "--ff-only", "origin/main"],
                                     ["uv", "sync", "--frozen"] + (["--extra", "gpu"] if (PROJECT_ROOT / ".venv/Lib/site-packages/nvidia/cublas").exists() else []))):
                say.step(n + 2, 5, ("taking the new version", "installing what it needs")[n])
                say("> " + " ".join(cmd))
                if (code := self._run_logged(cmd, say, str(PROJECT_ROOT))) != 0:
                    raise ValueError(f"'{' '.join(cmd)}' ended with exit code {code}; the lines above say why")
            # The new version may need a newer outside tool (on 1 December 2026 Twitch began to refuse the older download tool).
            # The setup script that just arrived knows which; before, this was a second button to find and press (Repair).
            say.step(4, 5, "fetching the tools the new version needs")
            if sys.platform == "win32":
                code = self._run_logged(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PROJECT_ROOT / "setup.ps1"),
                                         "-DataDir", str(self.cfg.data_dir), "-NoShortcut", "-ToolsOnly"], say, str(PROJECT_ROOT))
                if code != 0:
                    say(f"THE TOOLS COULD NOT ALL BE FETCHED (the step ended with exit code {code}; the lines above say why). The program itself is updated. "
                        "Open Settings, Setup check, and press Repair when the internet works again.")
            # The speech model is NOT tried here any more. Loading it takes from one minute to a quarter of an hour, and all that
            # time the program was not restarted and a watch that was stopped for the update stayed stopped (seen on a test
            # copy on 2026-12-03: twelve and a half minutes). It is tried by the program that comes back, in the background.
            say.step(5, 5, "noting the new version")
            cfg = self.reload()
            health.after_update(cfg)
            if os.environ.get("CLIPPER_LAUNCHER") and self.shutdown:
                say("updated. Restarting the program now; this page reconnects by itself." + (" Watching starts again after the restart." if resume else ""))
                self.exit_code = 42
                threading.Timer(1.5, self.shutdown).start()
                return True
            say("updated. Now close the program (Ctrl+C in its terminal) and start it again.")
            return False

        return self._maintain("Update", work)

    def restart(self) -> dict:
        """Start the program again (only possible when it was started with the launcher, which waits for this)."""
        if not (os.environ.get("CLIPPER_LAUNCHER") and self.shutdown):
            raise ValueError("this copy was started from a terminal, so it cannot restart itself. Press Ctrl+C there and start it again, "
                             "or start it with Stream-Clipper.cmd next time")
        if self.watching() or self.running() or self.finishing or self.maint["running"]:
            raise ValueError("something is still running (watching, a finished stream, making videos or a check). Stop it or wait, then restart")
        self.exit_code = 42
        threading.Timer(0.8, self.shutdown).start()
        return {"restarting": True}
