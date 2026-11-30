"""verify sections (contract §12): the front page and one page per section,
each with at least one link to an existing article."""

import urllib.parse
from pathlib import Path

from lamirada import taxonomy
from lamirada.verify import common


def article_links(site, page):
    """Links of `page` to article pages that exist in `site`."""
    found = []
    for href in common.parse_page(page).links:
        path = urllib.parse.urlsplit(href).path
        if common.ARTICLE_URL.fullmatch(path) and (Path(site) / path.strip("/") / "index.html").is_file():
            found.append(path)
    return found


def main(args):
    site = Path(args.site)
    failures = []
    pages = ["index.html"] + [f"{slug}/index.html" for slug, _, _ in taxonomy.SECTIONS]
    for rel in pages:
        page = site / rel
        if not page.is_file():
            failures.append(f"{rel}: missing page")
        elif not article_links(site, page):
            failures.append(f"{rel}: no link to an article")
    return common.finish(failures)
