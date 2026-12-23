"""Every reference has a browsable offline overview and a way back to the source."""

from html.parser import HTMLParser
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


class Page(HTMLParser):
    def __init__(self, path: Path):
        super().__init__()
        self.links = set()
        self.header_links = set()
        self.ids = set()
        self.in_header = False
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "header":
            self.in_header = True
        if "id" in attributes:
            self.ids.add(attributes["id"])
        for key in ("href", "src"):
            if key in attributes:
                self.links.add(attributes[key])
                if self.in_header and tag == "a":
                    self.header_links.add(attributes[key])

    def handle_endtag(self, tag):
        if tag == "header":
            self.in_header = False


def test_overviews_link_to_their_reference_and_appear_on_the_index():
    index = Page(DOCS / "index.html")
    assert "README.md" in index.header_links
    for source in DOCS.glob("*.md"):
        if source.name == "README.md":
            continue
        overview = source.with_suffix(".html")
        assert overview.name in index.links
        page = Page(overview)
        assert source.name in page.header_links
        assert "index.html" in page.header_links


def test_links_and_assets_resolve_offline():
    pages = {path.name: Page(path) for path in DOCS.glob("*.html")}
    for name, page in pages.items():
        for link in page.links:
            path, _, anchor = link.partition("#")
            target = DOCS / (path or name)
            assert target.is_file() and target.resolve().is_relative_to(DOCS), (name, link)
            if anchor:
                assert anchor in pages[target.name].ids, (name, link)
