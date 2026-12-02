import pytest

from clipper.posting import tracker


def test_posts_are_logged_edited_and_added_up(tmp_path):
    a = tracker.add(tmp_path, {"clip": "twitch_1/0h01m00s", "channel": "Lacy", "platform": "TikTok", "url": "https://tiktok.com/x", "campaign": "Reach"})
    b = tracker.add(tmp_path, {"clip": "twitch_1/0h05m00s", "channel": "Lacy", "platform": "YouTube Shorts", "campaign": "Reach"})
    tracker.update(tmp_path, a["id"], {"views": "12500", "payout": "5.25", "status": "paid"})
    tracker.update(tmp_path, b["id"], {"views": 800, "status": "rejected", "reason": "missing tag"})
    rows = tracker.load(tmp_path)
    assert rows[0]["views"] == 12500 and rows[0]["payout"] == 5.25 and rows[1]["reason"] == "missing tag"
    t = tracker.totals(rows)
    assert (t["posts"], t["views"], t["payout"], t["rejected"], t["paid"]) == (2, 13300, 5.25, 1, 1)
    assert t["campaigns"]["Reach"]["views"] == 13300
    assert tracker.to_csv(rows).splitlines()[0].startswith("clip,channel,title,version,campaign,platform,url")
    assert tracker.delete(tmp_path, a["id"]) == 1 and len(tracker.load(tmp_path)) == 1


def test_same_clip_to_the_same_campaign_is_refused_unless_confirmed(tmp_path):
    tracker.add(tmp_path, {"clip": "twitch_1/0h01m00s", "campaign": "Reach", "version": "A"})
    with pytest.raises(ValueError, match="already logged"):
        tracker.add(tmp_path, {"clip": "twitch_1/0h01m00s", "campaign": "reach", "version": "B"})  # B is the same clip
    tracker.add(tmp_path, {"clip": "twitch_1/0h01m00s", "campaign": "Other campaign"})  # another campaign is fine
    tracker.add(tmp_path, {"clip": "twitch_1/0h01m00s", "campaign": "Reach"}, allow_duplicate=True)
    assert len(tracker.load(tmp_path)) == 3


def test_bad_values_are_refused_with_a_reason(tmp_path):
    row = tracker.add(tmp_path, {"clip": "c"})
    for changes, says in (({"views": -5}, "negative"), ({"platform": "MySpace"}, "platform"), ({"status": "viral"}, "status"),
                          ({"url": "tiktok.com/x"}, "http"), ({"id": "x"}, "cannot be changed")):
        with pytest.raises(ValueError, match=says):
            tracker.update(tmp_path, row["id"], changes)
    with pytest.raises(KeyError):
        tracker.update(tmp_path, "nope", {"views": 1})


def test_campaign_check_before_any_video_is_made():
    from clipper.posting.brief import Brief
    from clipper.posting.post import campaign_check

    brief = Brief(name="Test", min_duration_s=15, max_duration_s=25, required_tags=["#ad"], require_disclosure_overlay=True)
    state = {"start_s": 100, "end_s": 130, "title": "A title", "tags": ["#gta"], "channel": "Lacy", "source_url": "https://www.twitch.tv/lacy"}
    issues = campaign_check(state, brief)
    text = " | ".join(i["message"] for i in issues if i["level"] == "fail")
    assert "30" in text and "disclosure" in text.lower()  # too long, and no on-screen label yet
    fixed = campaign_check({**state, "cut_end_s": 122, "disclosure": True}, brief)
    assert not [i for i in fixed if i["level"] == "fail"]  # the required tag is added to the caption automatically


def test_a_damaged_record_is_never_written_over(tmp_path, caplog):
    """SQA 2026-12-02: one stray comma in tracker.json made the list read as empty, and the next "Add to Posted and
    earnings" then wrote a record with that one row: every earlier post, its views and its payout were gone."""
    import json

    from clipper.posting import tracker

    for n in range(3):
        tracker.add(tmp_path, {"clip": f"twitch_1/0h0{n}m00s", "title": f"clip {n}", "platform": "TikTok", "views": 100 * n, "payout": n}, allow_duplicate=True)
    good = (tmp_path / "tracker.json").read_text(encoding="utf-8")
    backup = json.loads((tmp_path / "tracker.backup.json").read_text(encoding="utf-8"))
    assert len(backup) == 2                                                    # the record from before the latest change
    (tmp_path / "tracker.json").write_text(good.replace("[", "[,", 1), encoding="utf-8")   # the stray comma
    tracker.problem = ""
    with caplog.at_level("ERROR"):
        rows = tracker.load(tmp_path)
    assert [r["title"] for r in rows] == ["clip 0", "clip 1"]                   # the last good copy is back, not an empty list
    aside = list(tmp_path.glob("tracker.damaged-*.json"))
    assert len(aside) == 1 and aside[0].read_text(encoding="utf-8").startswith("[,")   # the damaged file is kept, untouched
    assert "was damaged" in tracker.problem and aside[0].name in tracker.problem and "2 post(s)" in tracker.problem
    assert "THE RECORD OF WHAT WAS POSTED IS DAMAGED" in caplog.text
    tracker.add(tmp_path, {"clip": "twitch_1/0h09m00s", "title": "after", "platform": "TikTok"}, allow_duplicate=True)
    assert [r["title"] for r in tracker.load(tmp_path)] == ["clip 0", "clip 1", "after"]


def test_a_damaged_record_with_no_good_copy_starts_empty_and_keeps_the_file(tmp_path):
    from clipper.posting import tracker

    (tmp_path / "tracker.json").write_text('{"not": "a list"}', encoding="utf-8")
    tracker.problem = ""
    assert tracker.load(tmp_path) == []
    assert len(list(tmp_path.glob("tracker.damaged-*.json"))) == 1 and not (tmp_path / "tracker.json").exists()
    assert "Nothing was deleted" in tracker.problem
    (tmp_path / "tracker.json").write_text("", encoding="utf-8")                # an empty file is an empty record, not a damaged one
    tracker.problem = ""
    assert tracker.load(tmp_path) == [] and tracker.problem == ""

