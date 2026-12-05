"""Ahmad's colleague, 2026-12-05: "out of 10, 7 are not working", and a photo of "Another job is still running in this box".

What was found on a real recording (ohnePixel, 1440p60): left to itself the Twitch tool takes the best picture quality, and
since about 3 December 2026 Twitch gives the ones above 1080p to signed-in viewers only: "403 (Forbidden)" for every clip of
such a channel. A quality the recording does not have is treated by the tool as "the best" too. So the program now reads the
recording's own list and names a quality that is in it. The message blamed an old tool for every crash; and Try again was
refused while another job ran, which is nearly always the case when several clips failed.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

import clipper
from clipper.app import control, health, review
from clipper.config import load_config
from clipper.core import plain, tools
from clipper.core.sources import parse_source
from clipper.streams import fetch

PAGE = clipper.page_source()

# What `TwitchDownloaderCLI info -f m3u8` printed for that recording on 2026-12-06, shortened. The 1440p quality is only in
# the "unavailable" note, and the tool leaves the comma out before STABLE-VARIANT-ID.
LISTING = '''#EXTM3U
#EXT-X-SESSION-DATA:DATA-ID="com.amazon.ivs.unavailable-media",VALUE="W3siU1RBQkxFLVZBUklBTlQtSUQiOiIxNDQwcDYwIn1d"
#EXT-X-STREAM-INF:BANDWIDTH=7500000,CODECS="avc1.4D402A,mp4a.40.2",RESOLUTION=1920x1080,FRAME-RATE=60.000STABLE-VARIANT-ID="1080p60",IVS-NAME="1080p60"
https://example.invalid/1080p60/index-dvr.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=3100000,CODECS="avc1.4D4020,mp4a.40.2",RESOLUTION=1280x720,FRAME-RATE=60.000STABLE-VARIANT-ID="720p60",IVS-NAME="720p60"
https://example.invalid/720p60/index-dvr.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1200000,CODECS="avc1.4D401F,mp4a.40.2",RESOLUTION=852x480,FRAME-RATE=30.001STABLE-VARIANT-ID="480p30",IVS-NAME="480p"
https://example.invalid/480p30/index-dvr.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=14052,CODECS="mp4a.40.2",STABLE-VARIANT-ID="audio_only",IVS-NAME="Audio Only"
https://example.invalid/audio_only/index-dvr.m3u8
'''
FORBIDDEN = ("ohnepixel: Twitch range download failed: exit code 3762504530: Unhandled exception. "
             "System.Net.Http.HttpRequestException: Response status code does not indicate success: 403 (Forbidden).")


def _cfg(tmp_path):
    cfg = load_config()
    cfg.paths.data_dir = str(tmp_path)
    cfg.watch.autostart = False
    return cfg


@pytest.fixture(autouse=True)
def nothing_remembered():
    fetch._QUALITY.clear()
    yield
    fetch._QUALITY.clear()


# ---------------- which picture quality is asked for ----------------

def test_the_list_is_read():
    assert fetch.twitch_qualities(LISTING) == [(1080, 60), (720, 60), (480, 30)]          # the sound-only one is not a picture
    assert fetch.twitch_qualities("") == [] and fetch.twitch_qualities("[STATUS] - Fetching Video Info [1/1]") == []
    assert fetch.twitch_qualities("#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1280x720") == [(720, 0)]   # frames not said


def test_a_quality_that_is_really_there_is_named():
    assert fetch.pick_quality([(1080, 60), (720, 60), (480, 30)], 1080) == "1080p60"
    assert fetch.pick_quality([(1440, 60), (936, 60), (720, 60)], 1080) == "936p60"       # no 1080p there: the next one down, by its own name
    assert fetch.pick_quality([(720, 60), (720, 30), (480, 30)], 1080) == "720p60"        # a 720p channel
    assert fetch.pick_quality([(1080, 60), (720, 60), (480, 30)], 720) == "720p60"        # a lower height chosen in the settings
    assert fetch.pick_quality([(2160, 60), (1440, 60)], 1080) == "1440p60"                # all taller: the smallest there is
    assert fetch.pick_quality([(720, 0)], 1080) == "720p"
    assert fetch.pick_quality([], 1080) == "1080p"


def test_the_recording_is_asked_once_and_never_above_1080p(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    asked = []

    def run(cmd, **kw):
        asked.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, LISTING, "")

    monkeypatch.setattr(fetch, "twitch_downloader", lambda data_dir: "TwitchDownloaderCLI")
    monkeypatch.setattr(fetch, "run", run)
    assert fetch.twitch_quality("2949940903", cfg) == "1080p60"
    assert asked[0][:4] == ["TwitchDownloaderCLI", "info", "--id", "2949940903"] and "m3u8" in asked[0]
    assert fetch.twitch_quality("2949940903", cfg) == "1080p60" and len(asked) == 1       # a job of many clips asks once
    cfg.fetch.max_height = 2160                                                           # a setting above what Twitch gives without signing in
    fetch._QUALITY.clear()
    monkeypatch.setattr(fetch, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, LISTING.replace("1920x1080", "2560x1440"), ""))
    assert fetch.twitch_quality("1", cfg) == "720p60"


def test_when_the_list_cannot_be_read_the_height_is_still_named(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    monkeypatch.setattr(fetch, "twitch_downloader", lambda data_dir: "TwitchDownloaderCLI")

    def fail(cmd, **kw):
        raise tools.ToolError("asking Twitch which picture qualities this recording has failed: exit code 1")

    monkeypatch.setattr(fetch, "run", fail)
    assert fetch.twitch_quality("5", cfg) == "1080p" and "5" not in fetch._QUALITY        # asked again the next time
    monkeypatch.setattr(fetch, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    assert fetch.twitch_quality("5", cfg) == "1080p"


def test_every_twitch_download_names_its_quality(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    ran = []

    def run(cmd, **kw):
        ran.append(list(cmd))
        if "info" in cmd:
            return subprocess.CompletedProcess(cmd, 0, LISTING, "")
        Path(cmd[cmd.index("-o") + 1]).write_bytes(b"v" * 5000)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(fetch, "twitch_downloader", lambda data_dir: "TwitchDownloaderCLI")
    monkeypatch.setattr(fetch, "find_tool", lambda name, data_dir: name)
    monkeypatch.setattr(fetch, "run", run)
    fetch.fetch_range(parse_source("https://www.twitch.tv/videos/2949940903"), 600, 630, tmp_path / "a" / "source.mp4", cfg)
    download = next(c for c in ran if "videodownload" in c)
    assert download[download.index("-q") + 1] == "1080p60"                                # it used to pass no quality at 1080: the tool took 1440p


# ---------------- the messages ----------------

def test_each_fault_gets_its_own_words():
    refused = plain.explain("22:41:10 draft failed: " + FORBIDDEN)
    assert refused["known"] and "1080p" in refused["what"] and "signed-in" in refused["what"] and "1.56.6" not in refused["what"]
    assert "Update now" in refused["do"] and "Try again" in refused["do"]
    lines = plain.explain(FORBIDDEN.replace("Unhandled exception. ", "Unhandled exception.\n"))   # the reason on a line of its own
    assert lines["what"] == refused["what"]
    # the trail-only text of clips made before 3 December 2026: the old tool, as before
    old = plain.explain("02:28:30 draft failed: jynxzi: Twitch range download failed: exit code 3762504530:    at System.Threading.Tasks.Task.ThrowIfExceptional(Boolean x) |    at TwitchDownloaderCLI.Program.Main(String[] args)")
    assert "1.56.6" in old["what"] and "Repair" in old["do"]
    gone = plain.explain("jynxzi: Twitch range download failed: exit code 3762504530: Unhandled exception. System.AggregateException: One or more errors occurred. (Invalid VOD, deleted/expired VOD possibly?)")
    assert "deleted or has expired" in gone["what"]
    # any other crash of the tool is not blamed on an old tool
    other = plain.explain("x: Twitch range download failed: exit code 3762504530: Unhandled exception. System.IO.IOException: There is not enough space on the disk.")
    assert other["known"] and "1.56.6" not in other["what"] and "Technical details" in other["what"] and "Try again" in other["do"]
    for pattern, _what, _do in plain.RULES:                                               # the page uses the same patterns
        assert "(?<" not in pattern and "(?i" not in pattern


# ---------------- Try again waits for its turn ----------------

def _clip(tmp_path, cid, **extra):
    d = tmp_path / "work" / "twitch_9" / "clips" / cid
    d.mkdir(parents=True)
    state = {"id": cid, "start_s": 600.0, "end_s": 630.0, "status": "candidate", "vod_url": "https://www.twitch.tv/videos/9", "error": "22:41:10 draft failed: " + FORBIDDEN, **extra}
    (d / "clip.json").write_text(json.dumps(state), encoding="utf-8")
    return d


def _control(tmp_path, monkeypatch):
    c = control.Control(_cfg(tmp_path))
    started: list[list[str]] = []
    busy = {"now": False}
    monkeypatch.setattr(health, "captions_blocked", lambda cfg, name=None: "")
    monkeypatch.setattr(c, "running", lambda: busy["now"])
    monkeypatch.setattr(c, "_start_job", lambda cmd, first_line: started.append(cmd[1:]) or {"running": True})
    monkeypatch.setattr(c, "_redo_when_free", lambda: None)                               # no thread in a test: the turn is given by hand
    return c, started, busy


def test_try_again_waits_while_another_job_runs(tmp_path, monkeypatch):
    c, started, busy = _control(tmp_path, monkeypatch)
    for cid in ("0h10m00s", "0h20m00s", "0h30m00s", "0h40m00s"):
        _clip(tmp_path, cid)
    c.start_redo({"keys": ["twitch_9/0h10m00s"]})
    assert started == [["twitch_9/0h10m00s"]] and c.redo_now == {"twitch_9/0h10m00s"}
    busy["now"] = True
    r = c.start_redo({"keys": ["twitch_9/0h20m00s"]})                                     # it was refused: "another job is still running in this box"
    assert r["queued"] == 1 and r["redo_waiting"] == 1 and len(started) == 1
    r = c.start_redo({"keys": ["twitch_9/0h20m00s", "twitch_9/0h30m00s", "twitch_9/0h40m00s"]})    # "Try the failed clips again", with one that waits already
    assert r["queued"] == 2 and r["queued_already"] == 1 and c.redo_waiting == ["twitch_9/0h20m00s", "twitch_9/0h30m00s", "twitch_9/0h40m00s"]
    r = c.start_redo({"keys": ["twitch_9/0h10m00s"]})                                     # the one being made right now
    assert r["queued"] == 0 and r["queued_already"] == 1 and len(c.redo_waiting) == 3
    assert c.status()["redo_waiting"] == 3
    assert c._redo_next() == 0 and len(started) == 1                                      # the job still runs: nothing starts
    # the job ends; meanwhile one clip was rejected and one got its video another way
    busy["now"] = False
    (tmp_path / "work" / "twitch_9" / "clips" / "0h30m00s" / "clip.json").write_text(json.dumps({"id": "0h30m00s", "status": "rejected", "error": "x"}), encoding="utf-8")
    done = tmp_path / "work" / "twitch_9" / "clips" / "0h40m00s"
    (done / "clip.json").write_text(json.dumps({"id": "0h40m00s", "status": "candidate", "vod_url": "https://www.twitch.tv/videos/9"}), encoding="utf-8")
    (done / "source.mp4").write_bytes(b"v" * 5000)
    assert c._redo_next() == 1 and started[-1] == ["twitch_9/0h20m00s"] and c.redo_waiting == []
    assert c._redo_next() == 0


def test_a_start_that_fails_is_said_and_stop_empties_the_line(tmp_path, monkeypatch):
    c, started, busy = _control(tmp_path, monkeypatch)
    _clip(tmp_path, "0h10m00s")
    busy["now"] = True
    c.start_redo({"keys": ["twitch_9/0h10m00s"]})
    busy["now"] = False

    def refuse(cmd, first_line):
        raise ValueError("the program is being updated right now")

    monkeypatch.setattr(c, "_start_job", refuse)
    assert c._redo_next() == 0
    assert "COULD NOT BE STARTED" in c.run_problem and "being updated" in c.run_problem   # on the page, not only in a log
    # Stop means stop: what waited is not started afterwards
    busy["now"] = True
    c.redo_waiting = ["twitch_9/0h10m00s"]

    class Proc:
        pid = 0

        def poll(self):
            return None

        def terminate(self):
            pass

    c.run_proc = Proc()
    c.run_log_path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(control.Control, "status", lambda self: {})
    c.stop_run()
    assert c.redo_waiting == [] and "1 clip(s) that waited to be tried again were not started" in c.run_log_path.read_text(encoding="utf-8")


def test_a_new_version_gets_its_own_tries(tmp_path, monkeypatch):
    c = control.Control(_cfg(tmp_path))
    _clip(tmp_path, "0h10m00s", auto_retries=2, auto_retries_by="an older version")       # tried twice with the code that could not work
    _clip(tmp_path, "0h20m00s", auto_retries=2)                                           # tried twice before versions were noted
    _clip(tmp_path, "0h30m00s", auto_retries=2, auto_retries_by=review.RUNNING_STAMP)     # this version tried it twice
    assert c.failed_clips(automatic=True) == ["twitch_9/0h10m00s", "twitch_9/0h20m00s"]
    started = []
    monkeypatch.setattr(c, "start_redo", lambda raw: started.append(raw["keys"]))
    monkeypatch.setattr(health, "captions_blocked", lambda cfg, name=None: "")
    monkeypatch.setattr(health, "quick_checks", lambda cfg: [{"id": "TwitchDownloaderCLI", "state": "ok"}])
    assert c.retry_failed() == 2
    state = json.loads((tmp_path / "work" / "twitch_9" / "clips" / "0h10m00s" / "clip.json").read_text(encoding="utf-8"))
    assert state["auto_retries"] == 1 and state["auto_retries_by"] == review.RUNNING_STAMP
    assert c.retry_failed() == 2 and c.retry_failed() == 0                                # twice by this version, then only the button


# ---------------- the page ----------------

def test_the_page_says_that_a_clip_waits():
    assert "waits for its turn" in PAGE and "r.queued!==undefined" in PAGE
    assert "You do not need to press anything" in PAGE
    rules = plain.for_page()["rules"]                                                     # the same rules are handed to the page
    hit = next(r for r in rules if re.search(r[0], FORBIDDEN, re.I))
    assert "1080p" in hit[1]
