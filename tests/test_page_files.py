"""The review page is kept as one file per area (app/page) and handed to the browser as one document."""

import shutil
from pathlib import Path

import pytest

import clipper

HERE = Path(clipper.__file__).parent / "app" / "page"
PAGES = ("new", "live", "clips", "look", "posted", "setup", "settings")


def test_the_files_make_one_whole_page():
    page = clipper.page_source()
    frame = (HERE / "index.html").read_text(encoding="utf-8")
    scripts, styles = sorted((HERE / "scripts").glob("*.js")), sorted((HERE / "styles").glob("*.css"))
    assert len(scripts) >= 20 and len(styles) >= 9 and sorted(f.stem for f in (HERE / "pages").glob("*.html")) == sorted(PAGES)
    assert "/*[the s" not in page and "<!--[page:" not in page                       # every marker was filled
    assert page.count("<style>") == 1 and page.count("</style>") == 1 and page.count("<script>") == 1 and page.count("</script>") == 1
    at = page.index("<style>")
    for f in styles + [HERE / "pages" / f"{p}.html" for p in PAGES] + scripts:        # each piece is there whole, in this order
        text = f.read_text(encoding="utf-8")
        assert text.strip(), f.name
        at = page.index(text, at) + len(text)
    for f in scripts:
        assert "</script" not in f.read_text(encoding="utf-8"), f.name               # no piece can close the block early
    for f in styles:
        assert "</style" not in f.read_text(encoding="utf-8"), f.name
    for p in PAGES:
        assert frame.count(f"<!--[page: {p}.html]-->\n") == 1
        text = (HERE / "pages" / f"{p}.html").read_text(encoding="utf-8")
        assert text.lstrip().startswith("<section") and text.rstrip().endswith("</section>"), p


def test_the_pieces_are_joined_in_the_order_of_their_numbers():
    for folder, ext in (("scripts", "js"), ("styles", "css")):
        names = [f.name for f in sorted((HERE / folder).glob(f"*.{ext}"))]
        numbers = [int(n.split("-")[0]) for n in names]                               # every name starts with its number
        assert numbers == list(range(1, len(names) + 1)), names                       # no gap, no number used twice
    page = clipper.page_source()
    assert page.index("function go(p){") > page.index("const $=")                     # 18-pages.js after 01-core.js


def _copy(tmp_path, monkeypatch):
    shutil.copytree(HERE, tmp_path / "app" / "page")
    monkeypatch.setattr(clipper, "__file__", str(tmp_path / "__init__.py"))
    return tmp_path / "app" / "page"


def test_a_frame_without_a_marker_is_named_not_served_half(tmp_path, monkeypatch):
    page = _copy(tmp_path, monkeypatch)
    frame = page / "index.html"
    whole = frame.read_text(encoding="utf-8")
    frame.write_text(whole.replace("/*[the script: every file in scripts/, in the order of their numbers]*/\n", ""), encoding="utf-8")
    with pytest.raises(RuntimeError, match="marks the place of the script"):
        clipper.page_source()
    frame.write_text(whole.replace("<!--[page: look.html]-->\n", ""), encoding="utf-8")
    with pytest.raises(RuntimeError, match="marks the place of the look page"):
        clipper.page_source()


def test_a_missing_piece_is_named(tmp_path, monkeypatch):
    page = _copy(tmp_path, monkeypatch)
    (page / "pages" / "settings.html").unlink()
    with pytest.raises(RuntimeError, match=r"asks for <!--\[page: settings.html\]-->, but app/page/pages has no such file"):
        clipper.page_source()
    shutil.rmtree(page / "styles")
    (page / "styles").mkdir()
    with pytest.raises(RuntimeError, match="app/page/styles is empty"):
        clipper.page_source()


def test_the_served_page_is_the_whole_page():
    from clipper.app import review

    served = review.page_html("All streams", True)
    assert "function go(p){" in served and ":root{" in served and 'id="n-clips"' in served and "__TITLE__" not in served


def test_the_restart_stamp_sees_every_part_of_the_program(tmp_path, monkeypatch):
    """The page asks for a restart when the code on disk is newer than the code that is running. Since the code was put
    into parts, a change in any part must count, not only the files beside the server."""
    from clipper.app import review

    src = Path(clipper.__file__).parent
    shutil.copytree(src, tmp_path / "clipper", ignore=shutil.ignore_patterns("__pycache__", "fonts", "page"))
    monkeypatch.setattr(review, "__file__", str(tmp_path / "clipper" / "app" / "review.py"))
    first = review.code_stamp()
    assert first == review.code_stamp()
    target = tmp_path / "clipper" / "video" / "render.py"
    data = target.read_bytes()   # the other kind of line endings, whichever kind this copy was fetched with: the same code
    target.write_bytes(data.replace(b"\r\n", b"\n") if b"\r\n" in data else data.replace(b"\n", b"\r\n"))
    assert target.read_bytes() != data
    assert review.code_stamp() == first
    target.write_text(target.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    assert review.code_stamp() != first
