"""3 December 2026: every Twitch clip failed with a page of ".NET" lines and "no plain explanation".

Ahmad's colleague, watching a live channel: "when higher-score videos come, the videos are not made and this error appears".
The cause was not her laptop and not the score: on 1 December Twitch began to refuse TwitchDownloader 1.56.5 and older, for
every recording of every channel ("Invalid VOD, deleted/expired VOD possibly?"). Its makers answered with 1.56.6. Reproduced
on this PC with three channels' recordings; with 1.56.6 the same pieces downloaded.

What these tests hold in place: the program asks for the new version and says so when an older one is there; the setup
script fetches that same version and replaces an older one; a tool's crash shows its reason; a clip whose download failed
can be tried again, by itself or all of them at once.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

import clipper
from clipper.app import control, health
from clipper.config import load_config
from clipper.core import plain, tools
from clipper.pipeline import own_clips

ROOT = Path(clipper.__file__).resolve().parents[2]
SRC = Path(clipper.__file__).parent
PAGE = clipper.page_source()
CRASH = """Unhandled exception. System.AggregateException: One or more errors occurred. (Invalid VOD, deleted/expired VOD possibly?)
 ---> System.NullReferenceException: Invalid VOD, deleted/expired VOD possibly?
   at TwitchDownloaderCore.VideoDownloader.DownloadAsyncImpl(FileInfo outputFileInfo, FileStream outputFs, CancellationToken cancellationToken) in /home/runner/work/TwitchDownloader/TwitchDownloaderCore/VideoDownloader.cs:line 67
   --- End of inner exception stack trace ---
   at System.Threading.Tasks.Task.ThrowIfExceptional(Boolean includeTaskCanceledExceptions)
   at System.Threading.Tasks.Task.Wait(Int32 millisecondsTimeout, CancellationToken cancellationToken)
   at System.Threading.Tasks.Task.Wait()
   at TwitchDownloaderCLI.Modes.DownloadVideo.Download(VideoDownloadArgs inputOptions) in /home/runner/work/TwitchDownloader/TwitchDownloaderCLI/Modes/DownloadVideo.cs:line 23
   at CommandLine.ParserResultExtensions.WithParsed[T](ParserResult`1 result, Action`1 action)
   at TwitchDownloaderCLI.Program.Main(String[] args) in /home/runner/work/TwitchDownloader/TwitchDownloaderCLI/Program.cs:line 31"""


def _cfg(tmp_path):
    cfg = load_config()
    cfg.paths.data_dir = str(tmp_path)
    return cfg


# ---------------- the reason of a crash ----------------

def test_a_crashed_tool_shows_its_reason_not_only_where_it_crashed():
    """The last six lines of the crash are all "at ...": that is what was shown, and the line that says why was cut off."""
    assert all(line.strip().startswith("at ") for line in CRASH.splitlines()[-6:])          # what the page used to get
    got = tools.reason_lines(CRASH)
    assert got[0].startswith("Unhandled exception.") and "Invalid VOD, deleted/expired VOD possibly?" in got[0]
    assert not any(line.startswith("at ") or line.startswith("--- End of") for line in got)
    ordinary = "\n".join(f"line {i}" for i in range(10))
    assert tools.reason_lines(ordinary) == [f"line {i}" for i in range(4, 10)]             # an ordinary tool: its last six lines, as before
    assert [line.strip() for line in tools.reason_lines("   at Only.Frames()\n   at More.Frames()")] == ["at Only.Frames()", "at More.Frames()"]   # never nothing
    assert tools.reason_lines("") == []


def test_run_reports_the_reason(monkeypatch):
    monkeypatch.setattr(tools, "_run_plain", lambda cmd, timeout_s, cwd, input_text, enough: subprocess.CompletedProcess(cmd, 3762504530, "", CRASH))
    with pytest.raises(tools.ToolError) as e:
        tools.run(["TwitchDownloaderCLI", "videodownload"], what="jynxzi: Twitch range download")
    said = str(e.value)
    assert "exit code 3762504530" in said and "Invalid VOD, deleted/expired VOD possibly?" in said and "ThrowIfExceptional" not in said


def test_the_faults_are_explained_in_plain_words():
    new = plain.explain("jynxzi: Twitch range download failed: exit code 3762504530: Unhandled exception. System.AggregateException: One or more errors occurred. (Invalid VOD, deleted/expired VOD possibly?)")
    assert new["known"] and "Setup check" in new["do"] and "Try again" in new["do"]
    # the text clips made before the fix still carry: the trail only
    old = plain.explain("02:28:30 draft failed: jynxzi: Twitch range download failed: exit code 3762504530:    at System.Threading.Tasks.Task.ThrowIfExceptional(Boolean includeTaskCanceledExceptions) |    at TwitchDownloaderCLI.Program.Main(String[] args)")
    assert old["known"] and "1.56.6" in old["what"] and "Repair" in old["do"] and "Try again" in old["do"]
    too_old = plain.explain(tools.TOO_OLD.format(have="1.56.5", need="1.56.6"))
    assert too_old["known"] and "Repair" in too_old["do"]
    assert plain.explain("something nobody has seen before")["known"] is False


# ---------------- the version ----------------

def test_the_setup_script_fetches_the_version_the_program_asks_for():
    script = (ROOT / "setup.ps1").read_text(encoding="utf-8")
    version = re.search(r"\$TdVersion = '([\d.]+)'", script).group(1)
    assert tuple(int(x) for x in version.split(".")) == tools.TWITCHDOWNLOADER_MIN       # one number, kept in two places
    assert "releases/download/$TdVersion/TwitchDownloaderCLI-$TdVersion-Windows-x64.zip" in script
    assert "Get-Tool 'TwitchDownloaderCLI' $TdUrl 'twitchdownloader' $TdVersion" in script
    tool = script[script.index("function Get-Tool("):script.index("Write-Host '== External tools =='")]
    assert "-lt [version]$minVersion" in tool and "Fetching the newer one" in tool
    # the tool prints its version on the error channel: with errors set to stop, Windows PowerShell ended the whole setup there
    assert "$ErrorActionPreference = 'Continue'" in tool and "finally { $ErrorActionPreference = $was }" in tool
    assert "[IO.Path]::GetFileName(@($urls)[0])" in tool                                   # an older half-fetched zip is never continued with a newer one


def _fake_tool(tmp_path, monkeypatch, said):
    exe = tmp_path / "tools" / "twitchdownloader" / "TwitchDownloaderCLI.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(said.encode())
    asked = []

    def fake_run(cmd, **kw):
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", Path(cmd[0]).read_bytes().decode())   # on the error channel, as the real one does

    monkeypatch.setattr(tools, "_find", lambda name, folder: str(exe) if name == "TwitchDownloaderCLI" else None)
    monkeypatch.setattr(tools.subprocess, "run", fake_run)
    tools._versions.clear()
    return exe, asked


def test_an_older_tool_is_refused_in_words_that_say_what_to_press(tmp_path, monkeypatch):
    exe, asked = _fake_tool(tmp_path, monkeypatch, "TwitchDownloaderCLI 1.56.5+f8335cabef7436c362b13703359d440a26065bc4")
    assert tools.tool_version(str(exe)) == (1, 56, 5)
    with pytest.raises(tools.ToolError, match="too old: it is version 1.56.5.*before 1.56.6.*press Repair"):
        tools.twitch_downloader(tmp_path)
    tools.tool_version(str(exe))
    assert len(asked) == 1                                                                  # asked once, not on every look of the page
    exe.write_bytes(b"TwitchDownloaderCLI 1.56.6+4d82e292123c394ffe8fa06d7f2164b0c3db634f!")   # Repair put the newer one in place
    assert tools.tool_version(str(exe)) == (1, 56, 6) and tools.twitch_downloader(tmp_path) == str(exe)
    exe.write_bytes(b"a tool that does not say its version at all")
    assert tools.tool_version(str(exe)) is None and tools.twitch_downloader(tmp_path) == str(exe)   # not known to be old: it is tried
    fetch = (SRC / "streams" / "fetch.py").read_text(encoding="utf-8")
    assert fetch.count("twitch_downloader(cfg.data_dir)") == 3 and 'find_tool("TwitchDownloaderCLI"' not in fetch   # the chat, the video and the list of qualities all ask


def test_the_setup_check_turns_red_for_an_older_tool(tmp_path, monkeypatch):
    exe, _asked = _fake_tool(tmp_path, monkeypatch, "TwitchDownloaderCLI 1.56.5+abc")
    item = {i["id"]: i for i in health.quick_checks(_cfg(tmp_path))}["TwitchDownloaderCLI"]
    assert item["state"] == "bad" and "version 1.56.5 is on this computer" in item["detail"] and "YouTube and Kick are not affected" in item["detail"]
    assert "press Repair" in item["fix"] and "1.56.6" in item["fix"] and "Try again" in item["fix"]
    exe.write_bytes(b"TwitchDownloaderCLI 1.56.6+abc-")
    item = {i["id"]: i for i in health.quick_checks(_cfg(tmp_path))}["TwitchDownloaderCLI"]
    assert item["state"] == "ok" and "version 1.56.6" in item["detail"]


# ---------------- try again ----------------

def _failed(tmp_path, cid, **extra):
    d = tmp_path / "work" / "twitch_9" / "clips" / cid
    d.mkdir(parents=True)
    state = {"id": cid, "start_s": 600.0, "end_s": 630.0, "status": "candidate", "vod_url": "https://www.twitch.tv/videos/9", "platform": "twitch",
             "error": "02:28:30 draft failed: jynxzi: Twitch range download failed: exit code 3762504530:    at System...", **extra}
    (d / "clip.json").write_text(json.dumps(state), encoding="utf-8")
    return d


def test_try_again_makes_the_failed_drafts_and_leaves_decided_clips_alone(tmp_path, monkeypatch):
    a, b = _failed(tmp_path, "0h10m00s"), _failed(tmp_path, "0h20m00s", status="approved")
    rejected, binned = _failed(tmp_path, "0h30m00s", status="rejected"), _failed(tmp_path, "0h40m00s", status="deleted")
    nowhere = _failed(tmp_path, "0h50m00s")
    state = json.loads((nowhere / "clip.json").read_text(encoding="utf-8"))
    state.pop("vod_url")
    other = tmp_path / "work" / "twitch_8" / "clips" / "0h01m00s"
    other.mkdir(parents=True)
    (other / "clip.json").write_text(json.dumps(state), encoding="utf-8")                  # a clip that does not say where it comes from
    calls = []

    def fake_make(url, cfg, ids):
        calls.append((url, list(ids)))
        return [tmp_path / "work" / "twitch_9" / "clips" / i / "final.mp4" for i in ids]

    monkeypatch.setattr(own_clips, "_make_own", fake_make)
    made = own_clips.stage_redo(_cfg(tmp_path), ["twitch_9/0h10m00s", "twitch_9/0h20m00s", "twitch_9/0h30m00s", "twitch_9/0h40m00s", "twitch_8/0h01m00s", "bad-key"])
    assert calls == [("https://www.twitch.tv/videos/9", ["0h10m00s", "0h20m00s"])] and len(made) == 2
    for d, status in ((a, "candidate"), (b, "approved")):
        now = json.loads((d / "clip.json").read_text(encoding="utf-8"))
        assert "error" not in now and now["status"] == status                              # the old reason is gone; an approval stays an approval
    assert "error" in json.loads((rejected / "clip.json").read_text(encoding="utf-8"))      # rejected and binned clips are not made again
    assert "error" in json.loads((binned / "clip.json").read_text(encoding="utf-8"))


def test_the_page_can_start_it_and_only_for_clips_it_names(tmp_path, monkeypatch):
    c = control.Control(_cfg(tmp_path))
    started = []
    monkeypatch.setattr(c, "_captions_first", lambda: None)
    monkeypatch.setattr(c, "_start_job", lambda cmd, first: started.append(cmd) or {"running": True})
    assert c.start_redo({"keys": ["twitch_9/0h10m00s", "kick_abc-1/0h20m00sx2"]}) == {"running": True}
    assert started == [["redo", "twitch_9/0h10m00s", "kick_abc-1/0h20m00sx2"]]
    for bad in ({}, {"keys": []}, {"keys": ["../x/y"]}, {"keys": ["a/b", "--config"]}, {"keys": "twitch_9/0h10m00s"}, {"keys": ["a/b/c"]}):
        with pytest.raises(ValueError, match="No clip was named"):
            c.start_redo(bad)
    assert len(started) == 1
    server = (SRC / "app" / "review.py").read_text(encoding="utf-8")
    assert '"/api/redo": "start_redo"' in server and '"start_cut", "start_redo", "start_range"' in server


def test_the_page_offers_try_again_where_a_download_failed():
    for piece in ("const failed=!!c.error&&!c.video&&where!=='bin'&&where!=='rejected';", ">Try again</button>", "async function redo(keys){", "send('/api/redo',{keys:keys})",
                  "function redoAll(){", ">Try the '+fails+' failed clip'+(fails>1?'s':'')+' again</button>'"):
        assert piece in PAGE, piece
    tile = PAGE[PAGE.index("const quick=failed?"):PAGE.index(":where==='candidate'?'<button class=\"btn ok\"")]
    assert "Approve" not in tile and "redo([" in tile                                       # nothing to approve on a clip that has no video yet
    cli = (SRC / "cli.py").read_text(encoding="utf-8")
    assert 'sub.add_parser("redo"' in cli and "stage_redo(load_config(args.config), args.clips)" in cli


def test_the_tests_do_not_depend_on_what_started_them():
    """Repair runs the setup script from the page, the setup script runs the tests, and the page's own marks used to leak
    into them. The whole run is also made once with CLIPPER_ASK_FIRST=1 set outside before every push (see HANDOFF)."""
    import os

    assert "CLIPPER_ASK_FIRST" not in os.environ and "CLIPPER_CONFIG" not in os.environ
    conftest = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert 'monkeypatch.delenv("CLIPPER_ASK_FIRST", raising=False)' in conftest and 'monkeypatch.delenv("CLIPPER_CONFIG", raising=False)' in conftest
