"""Semi-automatic stream clipping pipeline."""

__version__ = "0.1.0"


def page_source() -> str:
    """The review page as one document, the way the browser gets it.

    It is kept in ``app/page``, one file per area so that no file is long:

    - ``index.html``: the frame (menu, top bar, the windows that open over the page), with one marker line for each page;
    - ``pages/``: the layout of each page of the menu (new, live, clips, look, posted, setup, settings);
    - ``styles/`` and ``scripts/``: the styles and the script, cut by area. Their files are joined in the order of the
      numbers their names start with; a new file gets the next number.

    Nothing is built or minified: the files are joined as they are, each time the page is asked for.
    """
    from pathlib import Path

    here = Path(__file__).parent / "app" / "page"
    page = (here / "index.html").read_text(encoding="utf-8")

    def put(mark: str, text: str, what: str) -> None:
        nonlocal page
        if page.count(mark) != 1:
            raise RuntimeError(f"app/page/index.html must hold the line {mark.strip()} exactly once (it marks the place of {what}); it holds it {page.count(mark)} times")
        page = page.replace(mark, text)

    for folder, mark, what in (("styles", "/*[the styles: every file in styles/, in the order of their numbers]*/\n", "the styles"),
                               ("scripts", "/*[the script: every file in scripts/, in the order of their numbers]*/\n", "the script")):
        files = sorted((here / folder).glob("*.css" if folder == "styles" else "*.js"))
        if not files:
            raise RuntimeError(f"app/page/{folder} is empty: the page has no {folder}")
        put(mark, "".join(f.read_text(encoding="utf-8") for f in files), what)
    for f in sorted((here / "pages").glob("*.html")):
        put(f"<!--[page: {f.name}]-->\n", f.read_text(encoding="utf-8"), f"the {f.stem} page")
    if "<!--[page: " in page:
        left = page[page.index("<!--[page: "):].split("-->")[0] + "-->"
        raise RuntimeError(f"app/page/index.html asks for {left}, but app/page/pages has no such file")
    return page
