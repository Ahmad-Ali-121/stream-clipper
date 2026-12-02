"""Eighth quality pass (2026-12-02): faults found by two independent reviews, one reading the code and one using the page
as a first-time user. Each test names what went wrong."""

import json
import time
from pathlib import Path

import pytest

import clipper
from clipper.app import bin as bin_mod
from clipper.app import review
from clipper.config import load_config
from clipper.core import work
from clipper.core.sources import Source
from clipper.pipeline import own_clips
from clipper.posting.post import safe_name
from clipper.writing import llm

PAGE = clipper.page_source()
SRC = Path(clipper.__file__).parent


def _cfg(tmp_path):
    cfg = load_config()
    cfg.paths.data_dir = str(tmp_path)
    return cfg


def _clip(tmp_path, cid="0h10m00s", video=True, **extra):
    d = tmp_path / "work" / "twitch_1" / "clips" / cid
    d.mkdir(parents=True)
    state = {"id": cid, "start_s": 600.0, "end_s": 630.0, "status": "candidate", "fetch_start_s": 590.0, "source_width": 1920, "source_height": 1080, **extra}
    (d / "clip.json").write_text(json.dumps(state), encoding="utf-8")
    if video:
        (d / "source.mp4").write_bytes(b"s" * 4000)
        (d / "final.mp4").write_bytes(b"f" * 1000)
    (d / "words.json").write_text("[]", encoding="utf-8")
    return d


# ---------------- the bin ----------------

def test_a_clip_without_a_video_file_is_in_the_bin_too_and_leaves_it_when_its_days_are_over(tmp_path):
    """A rejected clip whose downloads were cleared, or a draft that failed, has no .mp4. Deleted, it was in no list at
    all, its record and words stayed on disk for ever, and the message still said it could be brought back."""
    d = _clip(tmp_path, video=False, status="rejected")
    work_dir = d.parent.parent
    bin_mod.bin_clip(d)
    state = json.loads((d / "clip.json").read_text(encoding="utf-8"))
    assert bin_mod.in_bin(d, state) and review.list_clips([work_dir]) == [d]
    assert bin_mod.restore_clip(d)["status"] == "rejected"                       # and it can be brought back, as the message says
    bin_mod.bin_clip(d)
    state = json.loads((d / "clip.json").read_text(encoding="utf-8"))
    state["deleted_at"] = time.time() - 9 * 86400
    (d / "clip.json").write_text(json.dumps(state), encoding="utf-8")
    assert bin_mod.empty_old_bin([work_dir], 7) == 1 and not (d / "words.json").exists()
    assert not bin_mod.in_bin(d, json.loads((d / "clip.json").read_text(encoding="utf-8")))


def test_the_delete_route_keeps_a_binned_clip_unless_forever_is_said():
    routes = (SRC / "app" / "routes" / "clips.py").read_text(encoding="utf-8")
    body = routes[routes.index("def post_delete_or_restore(self,"):routes.index("def post_rewrite(self,")]
    keep = body.index('if isinstance(was, dict) and in_bin(d, was) and not body.get("forever"):')
    assert keep < body.index("mb = delete_clip(d)") and '{"binned": 1, "already": 1' in body
    assert body.index("if not isinstance(body, dict):") < keep                      # a list sent as the body is not "forever"


# ---------------- a person's own clips ----------------

def _own(tmp_path, a, b):
    work_dir = tmp_path / "work" / "twitch_1"
    return own_clips._own_drafts(Source(platform="twitch", video_id="1", url="https://www.twitch.tv/videos/1"), work_dir, {"channel": "lacy", "title": "t"}, [(a, b)], False)


def test_a_new_piece_never_wipes_a_clip_that_was_approved_edited_or_made(tmp_path):
    """Both reviews found this one: an approved clip of 10:00 to 10:30 with its videos made was replaced, text and all, by
    a new piece of 10:00 to 10:45, because both start at the same second and so share a folder name."""
    for touched in ({"status": "approved"}, {"held": True}, {"exports": {"a": "x.mp4"}}, {"copy_source": "edited"}, {"status": "deleted", "deleted_at": 1.0},
                    {"status_log": [{"to": "approved"}, {"to": "candidate"}]}):
        root = tmp_path / str(len(list(tmp_path.iterdir())))
        d = _clip(root, trigger="manual", source_range=[600.0, 630.0], title="Mine", hook="KEEP ME", **touched)
        ids = _own(root, 600.0, 645.0)
        assert ids == ["0h10m00sx"], touched
        old = json.loads((d / "clip.json").read_text(encoding="utf-8"))
        assert old["title"] == "Mine" and old["source_range"] == [600.0, 630.0] and (d / "final.mp4").exists() and (d / "source.mp4").exists(), touched
        new = json.loads((d.parent / "0h10m00sx" / "clip.json").read_text(encoding="utf-8"))
        assert new["source_range"] == [600.0, 645.0] and new["status"] == "candidate" and "title" not in new
    # a third piece at that second gets the next free folder, and the very same piece asked for again reuses its own
    assert _own(root, 600.0, 650.0) == ["0h10m00sx"]                                # the x one was an untouched draft: replaced, as before
    work.update_clip(root / "work" / "twitch_1" / "clips" / "0h10m00sx" / "clip.json", {"status": "approved"})
    assert _own(root, 600.0, 655.0) == ["0h10m00sx2"] and _own(root, 600.0, 655.0) == ["0h10m00sx2"]


def test_an_untouched_draft_of_your_own_is_still_replaced_and_a_found_clip_is_still_kept(tmp_path):
    d = _clip(tmp_path, trigger="manual", source_range=[600.0, 630.0])
    assert _own(tmp_path, 600.0, 640.0) == ["0h10m00s"] and not (d / "final.mp4").exists()   # your own draft, never looked at: one clip, not two
    other = tmp_path / "found"
    found = _clip(other, trigger="chat")                                             # found by the program at that second
    assert _own(other, 600.0, 640.0) == ["0h10m00sx"] and (found / "final.mp4").exists()


def test_a_record_that_cannot_be_read_this_moment_is_never_taken_for_empty(tmp_path):
    d = _clip(tmp_path, trigger="manual", source_range=[600.0, 630.0])
    (d / "clip.json").write_text("{ not json", encoding="utf-8")
    assert _own(tmp_path, 600.0, 640.0) == ["0h10m00sx"]
    assert (d / "clip.json").read_text(encoding="utf-8") == "{ not json" and (d / "final.mp4").exists()


# ---------------- a clip that cannot be drawn ----------------

def test_only_a_record_that_cannot_be_read_is_called_damaged():
    routes = (SRC / "app" / "routes" / "clips.py").read_text(encoding="utf-8")
    body = routes[routes.index("def get_clips(self,"):routes.index("def get_captions_file(self,")]
    assert "except OSError as e:" in body and "time.sleep(0.1)" in body               # looked at again before anything is said
    assert body.index("if isinstance(fault, ValueError):") < body.index('"temporary": True')
    assert "Nothing is lost: the page tries again" in body
    tile = PAGE[PAGE.index("if(c.broken&&c.temporary)return"):PAGE.index("if(c.broken)return")]
    assert "delClip" not in tile                                                   # no Delete on a clip that is only unreadable just now: that Delete is for good


# ---------------- names and plain text ----------------

def test_a_title_that_starts_with_a_word_windows_keeps_still_names_its_file(tmp_path):
    """"Con.fused by this" fell back to streamer and clip number without a word: Windows refuses CON, NUL, AUX, PRN, COM1...
    also with anything after a dot."""
    for title in ("con.fused by this", "Aux. cable drama", "COM1.5 times faster"):
        name = safe_name(title)
        assert name and "." not in name.split(" ")[0] and len(name) == len(title)
        made = tmp_path / (name + ".mp4")
        made.write_bytes(b"v")
        assert made.name in [f.name for f in tmp_path.iterdir()]                    # Windows itself is asked
    assert safe_name("CON") == "" and safe_name("nul.") == "" and safe_name("Console wars") == "Console wars"


def test_a_clip_with_no_streamer_gets_plain_text_that_makes_sense():
    """A first-time user cut a piece of their own video file: title "Stream stream moment", "Watch what Stream does next",
    hashtag "#Stream"."""
    said = {"transcript": "one two three four five six seven"}
    got = llm.fallback_copy({**said, "stream_title": "Demo stream"}, ["#gaming"])
    assert got["title"] == "Demo stream moment" and got["hook_b"] == "Watch what happens next" and got["intro"] == "Here is the moment."
    assert got["tags"] == [] and "Stream stream" not in json.dumps(got)          # no hashtag is guessed for a video nothing is known about
    assert llm.fallback_copy({**said, "stream_title": "My holiday video"}, [])["title"] == "My holiday video: a moment"
    assert llm.fallback_copy(said, [])["title"] == "Stream moment"
    named = llm.fallback_copy({**said, "channel": "Lacy"}, ["#gta"])                  # with a streamer: as before
    assert named["title"] == "Lacy stream moment" and named["tags"] == ["#Lacy", "#gta"] and named["intro"] == "Here's Lacy."


# ---------------- settings, clean-up, messages ----------------

def test_a_settings_file_given_with_config_is_remembered_for_the_whole_run(tmp_path, monkeypatch):
    """`clipper --config X review`: the first change on the page re-read the settings from the project's own file, and
    every job the page started used that one too, while the clip list still showed X's clips."""
    import os

    from clipper import cli

    monkeypatch.delenv("CLIPPER_CONFIG", raising=False)
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text((Path(clipper.__file__).resolve().parents[2] / "config.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "config.local.yaml").write_text(f"paths:\n  data_dir: {(tmp_path / 'data').as_posix()}\n", encoding="utf-8")
    seen = {}
    monkeypatch.setattr(cli, "_cmd_hardware", lambda args: seen.update(env=os.environ.get("CLIPPER_CONFIG"), data=str(load_config().data_dir)) or 0, raising=False)
    parser = cli.build_parser()
    args = parser.parse_args(["--config", str(cfg_file), "hardware"])
    assert args.config == str(cfg_file)
    try:
        cli.main(["--config", str(cfg_file), "hardware"])
    except SystemExit:
        pass
    assert os.environ.get("CLIPPER_CONFIG") == str(cfg_file.resolve())
    assert str(load_config().data_dir).replace("\\", "/") == (tmp_path / "data").as_posix()   # what Control.reload() and every job will read
    monkeypatch.delenv("CLIPPER_CONFIG", raising=False)


def test_a_campaign_is_a_name_from_the_list_never_a_path():
    from clipper.app import control

    for bad in ("../config", "..\\config", "a/b", "C:\\x", "name.yaml", "x" * 90):
        with pytest.raises(ValueError, match="choose a campaign from the list"):
            control.clean_options({"campaign": bad})
    assert control.clean_options({"campaign": ""}) == {"render": {"campaign": ""}}
    with pytest.raises(ValueError, match="there is no campaign file"):
        control.clean_options({"campaign": "no-such-campaign"})


def test_clean_up_leaves_the_download_of_a_clip_whose_videos_are_not_all_made(tmp_path, monkeypatch):
    """With "clear the big download of finished clips" on, a clip stopped before its B version lost its download, and Make
    videos then said its video was never downloaded and to reject it."""
    import os

    from clipper.pipeline import cleanup

    cfg = _cfg(tmp_path)
    cfg.cleanup.rejected_days, cfg.cleanup.finished_days = 0, 3
    monkeypatch.setattr(cleanup, "all_works", lambda c: [tmp_path / "work" / "twitch_1"])
    ready = tmp_path / "ready"
    ready.mkdir()
    (ready / "a.mp4").write_bytes(b"v")
    half = _clip(tmp_path, "0h01m00s", status="approved", exported=str(ready / "a.mp4"), exports={"a": str(ready / "a.mp4")}, ab=True, title="t", title_b="other")
    whole = _clip(tmp_path, "0h02m00s", status="approved", exported=str(ready / "a.mp4"), exports={"a": str(ready / "a.mp4")}, ab=False, title="t")
    old = time.time() - 10 * 86400
    for d in (half, whole):
        os.utime(d / "clip.json", (old, old))
    assert review.videos_made(whole, json.loads((whole / "clip.json").read_text(encoding="utf-8"))) is True
    assert review.videos_made(half, json.loads((half / "clip.json").read_text(encoding="utf-8"))) is False   # its B version is still to be made
    cleanup.auto_clean(cfg)
    assert (half / "source.mp4").exists() and not (whole / "source.mp4").exists()
    said = (SRC / "pipeline" / "finish.py").read_text(encoding="utf-8")
    assert said.count("or the download was cleared") == 2 and "its video was never downloaded (the draft failed). Reject it" not in said


def test_a_clip_left_for_later_is_not_shown_as_an_error():
    assert "(READY |INFO |left for later )" in PAGE
    videos = (SRC / "app" / "control" / "videos.py").read_text(encoding="utf-8")
    assert 'f"left for later (still approved): {name}"' in videos                    # the line the page must not paint red, whatever the title says


def test_the_sound_wave_says_why_ffmpeg_failed(tmp_path, monkeypatch):
    import subprocess

    from clipper.app import clips as clips_mod
    from clipper.core import tools

    d = _clip(tmp_path)
    monkeypatch.setattr(tools, "find_tool", lambda name, data_dir=None: "ffmpeg")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, b"", b"x\nsource.mp4: Invalid data found when processing input\n"))
    with pytest.raises(ValueError, match="could not be read .*Invalid data found"):
        clips_mod.wave_peaks(d, _cfg(tmp_path))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"", b""))
    with pytest.raises(ValueError, match="no sound to draw"):                        # a file that reads well and is silent is still said as that
        clips_mod.wave_peaks(d, _cfg(tmp_path))


def test_damaged_caption_styles_are_kept_aside_not_written_over(tmp_path, caplog):
    from clipper.app import control

    c = control.Control(_cfg(tmp_path))
    path = tmp_path / "caption_profiles.json"
    path.write_text('{"mine": {"font": "Arial"},,}', encoding="utf-8")
    with caplog.at_level("ERROR"):
        got = c._profiles_to_change()
    assert got == {} and not path.exists()
    kept = list(tmp_path.glob("caption_profiles.damaged-*.json"))
    assert len(kept) == 1 and "mine" in kept[0].read_text(encoding="utf-8") and "COULD NOT BE READ" in caplog.text
    path.write_text('{"mine": {"font": "Arial"}}', encoding="utf-8")
    assert c._profiles_to_change() == {"mine": {"font": "Arial"}}


# ---------------- what a first-time user ran into ----------------

def test_ai_can_be_switched_on_and_off_on_the_page_and_the_message_says_where():
    """Six places said "AI is switched off in the settings file (the line enabled: false under llm: ...)", and the page had
    no switch: a person who does not edit files could never turn it on."""
    from clipper.app import control

    assert control.clean_options({"llm_enabled": True}) == {"llm": {"enabled": True}}
    assert control.clean_options({"llm_enabled": False}) == {"llm": {"enabled": False}}
    with pytest.raises(ValueError, match="must be on or off"):
        control.clean_options({"llm_enabled": "yes"})
    cfg = load_config()
    cfg.llm.enabled = False
    why = llm.why_unavailable(cfg)
    assert "open Settings and switch on Use AI for titles and ratings" in why and "config.yaml" not in why and "llm:" not in why
    for piece in ('<input type="checkbox" id="a-on" data-yours onchange="saveAiOn()">', "act('/api/options',{llm_enabled:on})", "$('a-on').checked=s.ai.enabled!==false"):
        assert piece in PAGE, piece
    assert '"enabled": bool(cfg.llm.enabled)' in (SRC / "app" / "control" / "ai.py").read_text(encoding="utf-8")


def test_an_error_stays_until_it_is_read_and_a_new_page_starts_clean():
    core = PAGE[PAGE.index("function toast(msg,err){"):PAGE.index("let curTab=")]
    assert "if(!err)toastTimer=setTimeout(" in core and "9000" not in core            # only an ordinary message goes away by itself
    assert "msg.charAt(0).toUpperCase()" in core and "toastAt=Date.now()" in core
    assert "if(Date.now()-toastAt>600)$('toast').style.display='none';" in PAGE       # in go(): a message belongs to the page it was shown on


def test_times_that_cannot_be_are_said_beside_the_time_boxes():
    for piece in ("function ownOver(){", "function ownProblem(){", "Minutes and seconds go from 0 to 59.", 'id="m-timeprob" hidden',
                  "if(ownProblem()){ownHint();toast(ownProblem(),true);return}"):
        assert piece in PAGE, piece
    assert PAGE.count("if(ownProblem()){ownHint();toast(ownProblem(),true);return}") == 2   # the cutting-board button and the straight-away button
    from clipper.core import plain

    got = plain.explain("PipelineError: the end (0:01:39) is after the end of the video (0:00:44)")
    assert got and "after the end of the video" in json.dumps(got) and "Until the end of the video" in json.dumps(got)


def test_the_tile_names_its_buttons_and_its_score():
    tile = PAGE[PAGE.index("const quick=where==='candidate'?"):PAGE.index("return '<div class=\"edhead\">")]
    assert ">Reject</button>" in tile and "ICON.x" not in tile                        # a word, not a bare red cross
    for piece in (">Score '+c.points+'</span>", '<div class="tstat">', ".clips[data-filter=all] .tstat{display:block}", "'In the bin · '+c.bin_days_left",
                  "No clip matches your search.", ">Finish selecting</button>", "(c.made?'The finished video':'Draft with captions')"):
        assert piece in PAGE, piece


def test_a_newcomer_is_told_how_the_program_works():
    for piece in ('id="howto" hidden', "How Stream Clipper works", "<b>Find moments.</b>", "<b>Review.</b>", "<b>Make videos.</b>", "<b>Post them yourself.</b>",
                  "function howHide(){", "localStorage.setItem('howto','hidden')", 'id="howlink" hidden'):
        assert piece in PAGE, piece


def test_a_jobs_newest_line_is_shown_in_plain_words():
    for piece in ("function tidyLine(l){", "Loading the speech model (a minute or two the first time)…", "httpx", "function doneNote(s){", ">Open My clips</button>"):
        assert piece in PAGE, piece
    cli = (SRC / "cli.py").read_text(encoding="utf-8")
    assert "draft(s)" not in cli and '"1 draft is ready to review."' in cli and "Open the Cutting board on the review page" not in cli
    jobs = (SRC / "app" / "control" / "jobs.py").read_text(encoding="utf-8")
    assert "THE JOB FAILED at" in jobs and "ANALYSING THE FINISHED STREAM FAILED" not in jobs   # that headline was shown for every kind of job


def test_setup_check_and_ai_card_speak_plainly():
    from clipper.app import health

    assert health.ENCODER_NAMES["h264_qsv"] == "the Intel graphics chip (fast)" and "libx264" in health.ENCODER_NAMES
    cfg = load_config()
    assert llm.static_problem(cfg, "api") in ("", "no Claude key is saved on this computer (Settings, Keys)")
    src = (SRC / "app" / "health.py").read_text(encoding="utf-8") + (SRC / "video" / "thumbs.py").read_text(encoding="utf-8")
    assert "videos are made with" not in src and "Codex is signed in" not in src


# ---------------- an edit and a draft step that must not undo each other ----------------

def test_an_edit_removes_all_its_old_videos_or_none(tmp_path, monkeypatch):
    """The old videos were removed one by one. With the second one playing, the edit was refused, but the first video was
    already gone: a clip with half its videos and none of the change."""
    from clipper.app import edits

    d = _clip(tmp_path)
    for name in ("final_b.mp4", "explained.mp4"):
        (d / name).write_bytes(b"v")
    real = Path.rename

    def held(self, target):
        if self.name == "final_b.mp4":
            raise PermissionError(32, "in use")                                       # what Windows says while the video is playing
        return real(self, target)

    monkeypatch.setattr(Path, "rename", held)
    with pytest.raises(work.FileInUse, match="final_b.mp4 of clip 0h10m00s is in use"):
        edits.remove_all_or_none(d, {"final.mp4", "final_b.mp4", "explained.mp4", "not-there.mp4"})
    assert sorted(f.name for f in d.glob("*.mp4")) == ["explained.mp4", "final.mp4", "final_b.mp4", "source.mp4"] and not list(d.glob("*.deleting"))
    monkeypatch.setattr(Path, "rename", real)
    edits.remove_all_or_none(d, {"final.mp4", "final_b.mp4", "explained.mp4"})
    assert sorted(f.name for f in d.glob("*.mp4")) == ["source.mp4"] and not list(d.glob("*.deleting"))


def test_the_draft_step_writes_only_what_it_found_out(tmp_path, monkeypatch):
    """Making a draft looks at the video for seconds (its size, where the face is) and then wrote back the whole clip as it
    had read it before: a title typed on the page in those seconds was undone."""
    from clipper.pipeline import drafts
    from clipper.video import layout

    d = _clip(tmp_path, title="before", fetch_end_s=640.0)
    path = d / "clip.json"

    def slow_look(clip_dir, state, cfg):
        work.update_clip(path, {"title": "typed on the page meanwhile", "cut_end_s": 625.0})   # the person, while the step is busy
        return {**state, "layout": "split", "layout_reason": "a steady face"}

    monkeypatch.setattr(drafts, "probe", lambda out, cfg: {"width": 1280, "height": 720, "duration_s": 50.0, "fps": 30.0})
    monkeypatch.setattr(layout, "auto_layout", slow_look)
    monkeypatch.setattr(drafts, "done", lambda p: True)
    drafts._fetch_one(Source(platform="twitch", video_id="1", url="https://www.twitch.tv/videos/1"), d, _cfg(tmp_path))
    now = json.loads(path.read_text(encoding="utf-8"))
    assert now["title"] == "typed on the page meanwhile" and now["cut_end_s"] == 625.0     # the edit made meanwhile is still there
    assert now["source_width"] == 1280 and now["layout"] == "split" and now["layout_reason"] == "a steady face"   # and so is what the step found
