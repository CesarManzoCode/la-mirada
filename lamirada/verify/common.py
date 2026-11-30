"""Reading of the generated site for the verify commands (contract §12).

The commands read the files in the site directory, never the templates.
"""

import datetime
import re
from html.parser import HTMLParser
from pathlib import Path

ARTICLE_FILE = re.compile(r"[0-9]{4}/[0-9]{2}/[0-9]{2}/[^/]+/index\.html")
ARTICLE_URL = re.compile(r"/[0-9]{4}/[0-9]{2}/[0-9]{2}/[^/?#]+/")


def html_pages(site):
    """Every .html file under `site`, sorted."""
    return sorted(p for p in Path(site).rglob("*.html") if p.is_file())


def article_pages(site):
    """The article pages: /<AAAA>/<MM>/<DD>/<slug>/index.html."""
    root = Path(site)
    return [p for p in html_pages(site) if ARTICLE_FILE.fullmatch(p.relative_to(root).as_posix())]


def rel(site, path):
    return Path(path).relative_to(site).as_posix()


def is_aware_iso(text):
    """True if `text` is an ISO 8601 datetime with a time zone."""
    try:
        value = datetime.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return False
    return value.tzinfo is not None and value.utcoffset() is not None


class PageParser(HTMLParser):
    """What the checks need from one HTML page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta_name = {}
        self.meta_property = {}
        self.canonicals = []
        self.h1_count = 0
        self.times = []
        # One dict per figure: {"images": [alt or None, ...], "caption": text}.
        self.figures = []
        self.links = []
        # Attributes of every external script (with src) inside head.
        self.head_scripts = []
        self.json_ld = []
        self._in_head = False
        self._in_title = False
        self._figure = None
        self._in_caption = False
        self._json = None

    def handle_starttag(self, tag, attrs):
        a = {k: v if v is not None else "" for k, v in attrs}
        if tag == "head":
            self._in_head = True
        elif tag == "body":
            self._in_head = False
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            if "name" in a:
                self.meta_name[a["name"].lower()] = a.get("content", "")
            if "property" in a:
                self.meta_property[a["property"].lower()] = a.get("content", "")
        elif tag == "link":
            if "canonical" in a.get("rel", "").lower().split():
                self.canonicals.append(a.get("href", ""))
        elif tag == "h1":
            self.h1_count += 1
        elif tag == "time" and "datetime" in a:
            self.times.append(a["datetime"])
        elif tag == "figure":
            self._figure = {"images": [], "caption": ""}
            self.figures.append(self._figure)
        elif tag == "img" and self._figure is not None:
            self._figure["images"].append(a.get("alt") if "alt" in a else None)
        elif tag == "figcaption" and self._figure is not None:
            self._in_caption = True
        elif tag == "a" and "href" in a:
            self.links.append(a["href"])
        elif tag == "script":
            if self._in_head and "src" in a:
                self.head_scripts.append(a)
            if a.get("type", "").lower() == "application/ld+json":
                self._json = []

    def handle_endtag(self, tag):
        if tag == "head":
            self._in_head = False
        elif tag == "title":
            self._in_title = False
        elif tag == "figure":
            self._figure = None
            self._in_caption = False
        elif tag == "figcaption":
            self._in_caption = False
        elif tag == "script" and self._json is not None:
            self.json_ld.append("".join(self._json))
            self._json = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_caption and self._figure is not None:
            self._figure["caption"] += data
        if self._json is not None:
            self._json.append(data)


def parse_page(path):
    parser = PageParser()
    parser.feed(Path(path).read_text(encoding="utf-8"))
    parser.close()
    return parser


def finish(failures):
    """Print the result and return the exit code of §12 (0 or 1)."""
    if failures:
        for line in failures:
            print(line)
        return 1
    print("OK")
    return 0
