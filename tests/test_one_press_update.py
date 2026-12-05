"""Ahmad, 2026-12-03, about "Update, restart, stop watching, Repair, then Try again": "these are very long steps ... a layman
will not do it every time I make changes".

One press now: Update takes the new version, what it needs and the tools it needs, and restarts; while watching it asks once,
stops the watch and starts it again afterwards; clips whose download failed are tried again by themselves; a line on every
page says when a new version is ready; and updating by itself at the start is a switch that is off unless switched on.
"""

import json
import os
import threading
import time
from pathlib import Path

import pytest

import clipper
from clipper.app import control, health
from clipper.config import load_config

ROOT = Path(clipper.__file__).resolve().parents[2]
SRC = Path(clipper.__file__).parent
PAGE = clipper.page_source()


def _cfg(tmp_path):
    cfg = load_config()
    cfg.paths.data_dir = str(tmp_path)
    cfg.watch.autostart, cfg.watch.channels = False, ["lacy"]
    cfg.update.auto = False
    return cfg


def _control(tmp_path, monkeypatch):
    c = control.Control(_cfg(tmp_path))
    said: list[str] = []

    def maintain(name, work):          # the work is done at once, in the test's own thread
        def say(line):
            said.append(line)
        say.step = lambda i, n, text: said.append(f"step {i} of {n}: {text}")
        work(say)
        return {"done": name}

    monkeypatch.setattr(c, "_maintain", maintain)
    # An update reads the settings again from the settings file, which would swap this test's scratch folder for the real data
    # folder half-way (the first run of this test wrote its note there). The test keeps the settings it was given.
    monkeypatch.setattr(c, "reload", lambda: c.cfg)
    slow = []
    monkeypatch.setattr(health, "full_check", lambda *a, **k: slow.append(k))             # the "nothing new" branch may still check
    monkeypatch.setattr(health, "speech_model_there", lambda cfg, name=None: True)
    monkeypatch.setattr(health, "update_state", lambda fetch=False: {"can": False, "behind": 0, "why": ""})
    c.slow_checks = slow
    return c, said


# ---------------- the setup script ----------------

def test_the_setup_script_can_fetch_the_tools_and_stop_there():
    script = (ROOT / "setup.ps1").read_text(encoding="utf-8")
    assert "[switch]$ToolsOnly)" in script
    stop = script.index("if ($ToolsOnly) {")
    assert script.index("Get-Tool 'TwitchDownloaderCLI'") < stop < script.index("== Python environment")   # after the tools, before Python, the tests and the shortcut
    assert "exit 0" in script[stop:script.index("== Python environment")]


# ---------------- Update ----------------

def test_one_press_takes_the_version_what_it_needs_and_the_tools_then_restarts(tmp_path, monkeypatch):
    c, said = _control(tmp_path, monkeypatch)
    ran = []
    monkeypatch.setattr(health, "update_state", lambda fetch=False: {"can": True, "behind": 3, "why": ""})
    monkeypatch.setattr(c, "_run_logged", lambda cmd, say, cwd, **k: ran.append(cmd) or 0)
    monkeypatch.setattr(control.setup.sys, "platform", "win32")
    monkeypatch.setenv("CLIPPER_LAUNCHER", "1")
    stopped = threading.Event()
    c.shutdown = stopped.set
    c.start_update({})
    assert [cmd[:3] for cmd in ran[:2]] == [["git", "merge", "--ff-only"], ["uv", "sync", "--frozen"]]
    tools_step = ran[2]
    assert tools_step[0] == "powershell" and tools_step[-1] == "-ToolsOnly" and "-NoShortcut" in tools_step and str(tmp_path) in tools_step
    assert any(line.startswith("step 4 of 5: fetching the tools") for line in said) and any("Restarting the program now" in line for line in said)
    assert stopped.wait(5) and c.exit_code == 42                                         # the launcher starts it again
    # The restart does not wait for the speech model to load (on a test copy that took twelve and a half minutes, with the
    # watch stopped all that time). The program that comes back tries it in the background: the check is marked as due.
    assert c.slow_checks == []
    saved = json.loads((tmp_path / "health.json").read_text(encoding="utf-8"))
    assert saved["checked_at"] == 0 and "update" in saved


def test_a_tool_that_could_not_be_fetched_does_not_undo_the_update(tmp_path, monkeypatch):
    c, said = _control(tmp_path, monkeypatch)
    monkeypatch.setattr(health, "update_state", lambda fetch=False: {"can": True, "behind": 1, "why": ""})
    monkeypatch.setattr(c, "_run_logged", lambda cmd, say, cwd, **k: 1 if cmd[0] == "powershell" else 0)
    monkeypatch.setattr(control.setup.sys, "platform", "win32")
    monkeypatch.delenv("CLIPPER_LAUNCHER", raising=False)
    c.start_update({})
    assert any("THE TOOLS COULD NOT ALL BE FETCHED" in line and "press Repair" in line for line in said)
    assert any(line.startswith("updated.") for line in said)                              # the program itself is updated all the same


def test_update_still_waits_for_work_it_would_cut_off(tmp_path, monkeypatch):
    c, _said = _control(tmp_path, monkeypatch)
    monkeypatch.setattr(c, "running", lambda: True)
    with pytest.raises(ValueError, match="a job is still running"):
        c.start_update({"stop_watching": True})
    monkeypatch.setattr(c, "running", lambda: False)
    c.finishing = True
    with pytest.raises(ValueError, match="a job is still running"):
        c.start_update({})


def test_update_while_watching_asks_once_then_stops_and_resumes(tmp_path, monkeypatch):
    c, said = _control(tmp_path, monkeypatch)
    watching, calls = [True], []
    monkeypatch.setattr(c, "watching", lambda: watching[0])
    monkeypatch.setattr(c, "stop_watch", lambda: (calls.append("stop"), watching.__setitem__(0, False)))
    monkeypatch.setattr(c, "start_watch", lambda raw: (calls.append("start"), watching.__setitem__(0, True)))
    with pytest.raises(ValueError, match="WATCHING IS ON"):                               # never stopped without the person's yes
        c.start_update({})
    assert calls == []
    marker = tmp_path / "resume-watch.json"
    # nothing new on GitHub: the watch is started again at once
    monkeypatch.setattr(health, "update_state", lambda fetch=False: {"can": False, "behind": 0, "why": ""})
    c.start_update({"stop_watching": True})
    assert calls == ["stop", "start"] and not marker.exists() and any("watching was started again" in line for line in said)
    # a real update with a restart: the note stays for the program that comes back, and nothing is started here
    calls.clear()
    monkeypatch.setattr(health, "update_state", lambda fetch=False: {"can": True, "behind": 2, "why": ""})
    monkeypatch.setattr(c, "_run_logged", lambda cmd, say, cwd, **k: 0)
    monkeypatch.setenv("CLIPPER_LAUNCHER", "1")
    c.shutdown = lambda: None
    c.start_update({"stop_watching": True})
    assert calls == ["stop"] and marker.exists() and any("Watching starts again after the restart" in line for line in said)
    # an update that fails half-way: the watch is put back
    calls.clear()
    watching[0] = True
    marker.unlink()
    monkeypatch.setattr(c, "_run_logged", lambda cmd, say, cwd, **k: 7)
    with pytest.raises(ValueError, match="exit code 7"):
        c.start_update({"stop_watching": True})
    assert calls == ["stop", "start"] and not marker.exists()


def test_the_program_that_comes_back_starts_watching_again(tmp_path, monkeypatch):
    c = control.Control(_cfg(tmp_path))
    started = []
    monkeypatch.setattr(c, "start_watch", lambda raw: started.append(raw))
    marker = tmp_path / "resume-watch.json"
    c.autostart()
    assert started == []                                                                  # no note, and watching by itself is off
    marker.write_text("{}", encoding="utf-8")
    c.autostart()
    assert started == [{}] and not marker.exists()                                        # used once
    marker.write_text("{}", encoding="utf-8")
    old = time.time() - 2 * 3600
    os.utime(marker, (old, old))
    c.autostart()
    assert started == [{}] and not marker.exists()                                        # a note from hours ago starts nothing


# ---------------- failed clips, tried again without a press ----------------

def _clip(tmp_path, cid, **extra):
    d = tmp_path / "work" / "twitch_9" / "clips" / cid
    d.mkdir(parents=True)
    state = {"id": cid, "start_s": 600.0, "end_s": 630.0, "status": "candidate", "vod_url": "https://www.twitch.tv/videos/9", "error": "02:28:30 draft failed: ...", **extra}
    (d / "clip.json").write_text(json.dumps(state), encoding="utf-8")
    return d


def test_failed_clips_are_tried_again_by_themselves_twice_at_most(tmp_path, monkeypatch):
    c = control.Control(_cfg(tmp_path))
    _clip(tmp_path, "0h10m00s")
    from clipper.app import review

    mine = review.RUNNING_STAMP                                                           # tries count per version of the program
    _clip(tmp_path, "0h20m00s", status="approved", auto_retries=1, auto_retries_by=mine)
    _clip(tmp_path, "0h30m00s", status="rejected")                                        # given up by the person
    _clip(tmp_path, "0h40m00s", auto_retries=2, auto_retries_by=mine)                     # this version tried it twice already
    fine = _clip(tmp_path, "0h50m00s")
    (fine / "source.mp4").write_bytes(b"v" * 2000)                                        # its video is there: another kind of problem
    old = _clip(tmp_path, "1h00m00s")
    long_ago = time.time() - 20 * 86400
    os.utime(old / "clip.json", (long_ago, long_ago))                                     # that stream has left the site by now
    _clip(tmp_path, "1h10m00s", vod_url="")                                               # does not say where it comes from
    assert c.failed_clips() == ["twitch_9/0h10m00s", "twitch_9/0h20m00s", "twitch_9/0h40m00s", "twitch_9/1h00m00s"]     # what the button offers
    assert c.failed_clips(automatic=True) == ["twitch_9/0h10m00s", "twitch_9/0h20m00s"]
    started = []
    monkeypatch.setattr(c, "start_redo", lambda raw: started.append(raw["keys"]))
    monkeypatch.setattr(health, "captions_blocked", lambda cfg, name=None: "")
    monkeypatch.setattr(health, "quick_checks", lambda cfg: [{"id": "TwitchDownloaderCLI", "state": "ok"}])
    assert c.retry_failed() == 2 and started == [["twitch_9/0h10m00s", "twitch_9/0h20m00s"]]
    tries = lambda cid: json.loads((tmp_path / "work" / "twitch_9" / "clips" / cid / "clip.json").read_text(encoding="utf-8")).get("auto_retries")
    assert tries("0h10m00s") == 1 and tries("0h20m00s") == 2
    assert c.retry_failed() == 1 and started[-1] == ["twitch_9/0h10m00s"]                 # the second and last time for that one
    assert c.retry_failed() == 0 and len(started) == 2                                    # after that only the Try again button


def test_nothing_is_tried_again_while_it_could_not_work(tmp_path, monkeypatch):
    c = control.Control(_cfg(tmp_path))
    _clip(tmp_path, "0h10m00s")
    started = []
    monkeypatch.setattr(c, "start_redo", lambda raw: started.append(raw))
    monkeypatch.setattr(health, "captions_blocked", lambda cfg, name=None: "")
    monkeypatch.setattr(health, "quick_checks", lambda cfg: [{"id": "TwitchDownloaderCLI", "state": "bad"}])
    assert c.retry_failed() == 0                                                          # the download tool is too old: it would only fail again
    monkeypatch.setattr(health, "quick_checks", lambda cfg: [{"id": "TwitchDownloaderCLI", "state": "ok"}])
    monkeypatch.setattr(health, "captions_blocked", lambda cfg, name=None: "Captions are not set up")
    assert c.retry_failed() == 0
    monkeypatch.setattr(health, "captions_blocked", lambda cfg, name=None: "")
    monkeypatch.setattr(c, "running", lambda: True)
    assert c.retry_failed() == 0 and started == []
    assert "auto_retries" not in json.loads((tmp_path / "work" / "twitch_9" / "clips" / "0h10m00s" / "clip.json").read_text(encoding="utf-8"))   # a try that did not happen does not count
    setup = (SRC / "app" / "control" / "setup.py").read_text(encoding="utf-8")
    assert "self._retry_soon(3)" in setup                                                 # after a Repair that ended well
    assert "self._retry_soon(45)" in (SRC / "app" / "control" / "watching.py").read_text(encoding="utf-8")   # a little after the start


# ---------------- updating by itself, as a switch ----------------

def test_updating_by_itself_is_off_unless_switched_on(tmp_path, monkeypatch):
    assert load_config().update.auto is False or isinstance(load_config().update.auto, bool)
    from clipper.config import UpdateSettings

    assert UpdateSettings().auto is False                                                 # the rule stays: nothing is fetched without a press
    assert control.clean_options({"auto_update": True}) == {"update": {"auto": True}}
    with pytest.raises(ValueError, match="must be on or off"):
        control.clean_options({"auto_update": "yes"})

    def run(auto, began_ago=5.0, busy=False):
        c = control.Control(_cfg(tmp_path))
        c.cfg.update.auto = auto
        c.began = time.time() - began_ago
        asked = []
        monkeypatch.setattr(c, "start_update", lambda raw=None: asked.append(raw))
        monkeypatch.setattr(c, "running", lambda: busy)
        monkeypatch.setattr(health, "check_update", lambda cfg: {"can": True, "behind": 2, "why": ""})
        before = set(threading.enumerate())
        seen = c._health_status()
        for t in set(threading.enumerate()) - before:
            t.join(10)
        return asked, seen

    asked, seen = run(False)
    assert asked == [] and seen["auto_update"] is False
    asked, seen = run(True)
    assert asked == [{"stop_watching": True}] and seen["auto_update"] is True              # at the start, watching or not
    assert run(True, began_ago=3600)[0] == []                                             # only when the program starts, not hours into a session
    assert run(True, busy=True)[0] == []                                                  # never while a job would be cut off


# ---------------- the page ----------------

def test_every_page_says_when_a_new_version_is_ready_and_one_press_takes_it():
    for piece in ('<div id="updbar" hidden>', 'id="b-updnow" data-yours onclick="updateNow()">Update now</button>', 'onclick="updLater()"', "async function updateNow(){",
                  "send('/api/health/update',{stop_watching:w})", "Watching is stopped for the update and started again by itself afterwards",
                  "'A new version of Stream Clipper is ready'", '<div id="fixbar" hidden>', "function fixNow(){", ">Fix it now</button>",
                  '<input type="checkbox" id="h-auto" data-yours onchange="saveAutoUpdate()">', "act('/api/options',{auto_update:on})",
                  'id="b-hupdate" data-yours hidden onclick="updateNow()">Update</button>'):
        assert piece in PAGE, piece
    frame = (SRC / "app" / "page" / "index.html").read_text(encoding="utf-8")
    assert frame.index('id="updbar"') < frame.index("<!--[page: new.html]-->")           # above every page, not on one of them
    server = (SRC / "app" / "review.py").read_text(encoding="utf-8")
    assert '"clip_now", "start_update", "start_finish"' in server                         # the page's yes to stopping the watch reaches the program
