"""Exercise the offline documentation build and downloadable course materials."""
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from mkdocs.commands.build import build
from mkdocs.config import load_config


ROOT = Path(__file__).resolve().parents[1]


class PageLinks(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.links = []
        self.ids = set()
        self.navigation = set()
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "nav":
            self.navigation.add(data.get("aria-label"))
        if "id" in data:
            self.ids.add(data["id"])
        for key in ("href", "src"):
            if data.get(key):
                self.links.append(data[key])


def test_offline_site(tmp_path):
    config = load_config(config_file=str(ROOT / "mkdocs.yml"), site_dir=str(tmp_path), strict=True)
    build(config)
    pages = {p: PageLinks(p) for p in tmp_path.rglob("*.html")}
    for name in ("labs.html", "student-guide.html", "instructor-guide.html"):
        assert pages[tmp_path / name].navigation == pages[tmp_path / "getting-started.html"].navigation
    logo = "assets/library_logo.png"
    assert (tmp_path / logo).read_bytes() == (ROOT / "logo/library_logo.png").read_bytes()
    assert pages[tmp_path / "index.html"].links.count(logo) == 3  # Header, footer and favicon
    # The GitHub Pages error template uses absolute paths for unknown subdirectories.
    for path, page in pages.items():
        if path.name == "404.html":
            continue
        for link in page.links:
            parts = urlsplit(link)
            if parts.scheme or parts.netloc:
                continue
            target = (path.parent / unquote(parts.path)).resolve() if parts.path else path
            assert target.is_file(), (path, link)
            if parts.fragment:
                assert unquote(parts.fragment) in pages[target].ids, (path, link)
    for subdir, pattern, listing in (("labs/student", "*.ipynb", "labs.html"),
                                     ("examples", "*.py", "examples.html")):
        for source in (ROOT / subdir).glob(pattern):
            relative = source.relative_to(ROOT)
            assert relative.as_posix() in pages[tmp_path / listing].links
            assert (tmp_path / relative).read_bytes() == source.read_bytes()
    assert (tmp_path / "search/index.js").is_file()
    index = json.loads((tmp_path / "search/search_index.json").read_text(encoding="utf-8"))
    assert any(item["title"].startswith("Plant.run(") for item in index["docs"])
    assert {"export_comparison", "compare", "compare_replications"} <= pages[tmp_path / "api-reference.html"].ids
    assert "cv" in pages[tmp_path / "demo/assembly.html"].ids
    assert "time" in pages[tmp_path / "demo/batches.html"].ids
