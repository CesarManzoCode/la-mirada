"""verify article (contract §12): every article page has one h1, an ISO 8601
time[datetime], an image with alt and credit and a link to an official domain."""

import urllib.parse

from lamirada.verify import common

OFFICIAL_DOMAINS = (
    "contrataciondelestado.es",
    "contrataciondelsectorpublico.gob.es",
    "boe.es",
    "infosubvenciones.es",
    "pap.hacienda.gob.es",
)


def is_official(href):
    """True if `href` is an http(s) link to an official domain or one of its subdomains."""
    parts = urllib.parse.urlsplit(href)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https"):
        return False
    return any(host == d or host.endswith("." + d) for d in OFFICIAL_DOMAINS)


def check(page):
    """Reasons why the parsed article `page` fails, or []."""
    reasons = []
    if page.h1_count != 1:
        reasons.append(f"{page.h1_count} h1 elements, expected 1")
    if not any(common.is_aware_iso(t) for t in page.times):
        reasons.append("no time[datetime] with an ISO 8601 date-time and time zone")
    if not any(
        any(alt and alt.strip() for alt in f["images"]) and f["caption"].strip()
        for f in page.figures
    ):
        reasons.append("no figure with an image with alt and a credit in figcaption")
    if not any(is_official(href) for href in page.links):
        reasons.append("no link to an official domain")
    return reasons


def main(args):
    pages = common.article_pages(args.site)
    if not pages:
        return common.finish([f"{args.site}: no article pages"])
    failures = []
    for path in pages:
        for reason in check(common.parse_page(path)):
            failures.append(f"{common.rel(args.site, path)}: {reason}")
    return common.finish(failures)
