"""verify seo (contract §10, §12): title, meta description, absolute canonical
and Open Graph on every page; NewsArticle JSON-LD on every article."""

import json
import urllib.parse

from lamirada.verify import common

OPEN_GRAPH = ("og:title", "og:description", "og:url", "og:image", "og:type", "og:site_name", "og:locale")
NEWS_FIELDS = (
    "headline",
    "image",
    "datePublished",
    "dateModified",
    "author",
    "publisher",
    "mainEntityOfPage",
)
HEADLINE_MAX = 110


def is_absolute(url):
    parts = urllib.parse.urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def check_page(page):
    reasons = []
    if not page.title.strip():
        reasons.append("empty or missing title")
    if not page.meta_name.get("description", "").strip():
        reasons.append("empty or missing meta description")
    if len(page.canonicals) != 1:
        reasons.append(f"{len(page.canonicals)} canonical links, expected 1")
    elif not is_absolute(page.canonicals[0]):
        reasons.append(f"canonical is not absolute: {page.canonicals[0]}")
    for prop in OPEN_GRAPH:
        if not page.meta_property.get(prop, "").strip():
            reasons.append(f"missing {prop}")
    for prop in ("og:url", "og:image"):
        value = page.meta_property.get(prop, "").strip()
        if value and not is_absolute(value):
            reasons.append(f"{prop} is not absolute: {value}")
    return reasons


def news_article(page):
    """The first NewsArticle object of the page's JSON-LD, or None."""
    for text in page.json_ld:
        try:
            data = json.loads(text)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "NewsArticle":
                return item
    return None


def check_article(page):
    data = news_article(page)
    if data is None:
        return ["no NewsArticle JSON-LD"]
    reasons = [f"NewsArticle without {field}" for field in NEWS_FIELDS if not data.get(field)]
    headline = data.get("headline")
    if isinstance(headline, str) and len(headline) > HEADLINE_MAX:
        reasons.append(f"NewsArticle headline longer than {HEADLINE_MAX} characters")
    for field in ("datePublished", "dateModified"):
        if data.get(field) and not common.is_aware_iso(data[field]):
            reasons.append(f"NewsArticle {field} is not an ISO 8601 date-time with time zone")
    image = data.get("image")
    if image and not (
        isinstance(image, list) and all(isinstance(u, str) and is_absolute(u) for u in image)
    ):
        reasons.append("NewsArticle image is not a list of absolute URLs")
    return reasons


def main(args):
    pages = common.html_pages(args.site)
    if not pages:
        return common.finish([f"{args.site}: no HTML pages"])
    articles = set(common.article_pages(args.site))
    failures = []
    for path in pages:
        page = common.parse_page(path)
        reasons = check_page(page)
        if path in articles:
            reasons += check_article(page)
        failures += [f"{common.rel(args.site, path)}: {r}" for r in reasons]
    return common.finish(failures)
