"""verify sitemap (contract §10, §12): sitemap.xml is a valid urlset with every
article URL and no URL with «?»; sitemap-news.xml parses; robots.txt links both."""

import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

from lamirada.verify import common

NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def read_urlset(path, failures):
    """Parsed root of the urlset at `path`, or None after adding the reason."""
    name = path.name
    if not path.is_file():
        failures.append(f"{name}: missing")
        return None
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        failures.append(f"{name}: invalid XML: {e}")
        return None
    if root.tag != f"{NS}urlset":
        failures.append(f"{name}: root element is {root.tag}, expected {NS}urlset")
        return None
    return root


def main(args):
    site = Path(args.site)
    failures = []
    root = read_urlset(site / "sitemap.xml", failures)
    if root is not None:
        paths = set()
        for url in root.findall(f"{NS}url"):
            loc = (url.findtext(f"{NS}loc") or "").strip()
            if not loc:
                failures.append("sitemap.xml: url without loc")
                continue
            parts = urllib.parse.urlsplit(loc)
            if "?" in loc:
                failures.append(f"sitemap.xml: URL with '?': {loc}")
            if parts.scheme not in ("http", "https") or not parts.netloc:
                failures.append(f"sitemap.xml: URL is not absolute: {loc}")
            lastmod = url.findtext(f"{NS}lastmod")
            if lastmod is not None and not common.is_aware_iso(lastmod.strip()):
                failures.append(f"sitemap.xml: lastmod is not ISO 8601 with time zone: {loc}")
            paths.add(parts.path)
        for page in common.article_pages(site):
            path = "/" + common.rel(site, page).removesuffix("index.html")
            if path not in paths:
                failures.append(f"sitemap.xml: missing article {path}")
    read_urlset(site / "sitemap-news.xml", failures)
    robots = site / "robots.txt"
    if not robots.is_file():
        failures.append("robots.txt: missing")
    else:
        lines = robots.read_text(encoding="utf-8").splitlines()
        sitemaps = [l.split(":", 1)[1].strip() for l in lines if l.lower().startswith("sitemap:")]
        for name in ("sitemap.xml", "sitemap-news.xml"):
            if not any(
                urllib.parse.urlsplit(u).scheme in ("http", "https") and u.endswith("/" + name)
                for u in sitemaps
            ):
                failures.append(f"robots.txt: no absolute Sitemap link to {name}")
    return common.finish(failures)
