import pytest


@pytest.fixture(autouse=True)
def no_real_claude(monkeypatch):
    """Tests must never reach a real Claude: hide the Claude Code command unless a test puts a fake one in place."""
    from clipper.writing import llm

    monkeypatch.setattr(llm.shutil, "which", lambda name: None)


@pytest.fixture(autouse=True)
def no_background_setup_check(monkeypatch):
    """The page's controls start a full setup check by themselves the first time they are asked for their state. It
    loads the speech model in a program of its own (over a gigabyte) that outlives the test run. No test needs it."""
    from clipper.app import control

    monkeypatch.setattr(control.Control, "start_full_check", lambda self: {})


@pytest.fixture(autouse=True)
def no_real_setup_questions(monkeypatch):
    """The setup guide asks Claude Code and Codex whether they are installed and signed in. Tests must not run the
    real tools: they get a fixed answer unless a test puts its own in place."""
    from clipper.app import setupguide

    monkeypatch.setattr(setupguide, "_ask_tools", lambda: {"claude": {"installed": False, "signed_in": False},
                                                         "codex": {"installed": False, "signed_in": False}, "node": False, "winget": True})
    monkeypatch.setattr(setupguide, "_cache", {"at": 0.0, "value": None, "asking": False})


@pytest.fixture(autouse=True)
def not_started_by_the_page(monkeypatch):
    """The review page marks everything it starts with CLIPPER_ASK_FIRST (nothing big is downloaded without a press) and,
    when it was given one, with the settings file to use (CLIPPER_CONFIG). Repair and "Install the video tools" run the
    setup script from the page, and the setup script runs these tests: with those two marks still set, five tests failed
    and every Repair pressed on the page ended in a red "Tests failed", although it had done its work (found on 2026-12-03 by
    pressing Repair on a real copy). A test that wants either mark sets it itself."""
    monkeypatch.delenv("CLIPPER_ASK_FIRST", raising=False)
    monkeypatch.delenv("CLIPPER_CONFIG", raising=False)


@pytest.fixture(autouse=True)
def no_retry_by_itself(monkeypatch):
    """A little after it starts, the program tries again the clips whose download failed, in a job of its own. A test that
    starts the program's controls must not have that fire half a minute later, in the middle of some other test."""
    from clipper.app import control

    monkeypatch.setattr(control.Control, "_retry_soon", lambda self, seconds: None)
