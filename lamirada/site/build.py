"""build command (contract §8–§10, §13): the static site of the published articles."""

import copy
import datetime
import math
import shutil
from pathlib import Path

from lamirada import config as config_mod
from lamirada import fmt, images, store, taxonomy
from lamirada.site import templates

ROOT = Path(__file__).resolve().parents[2]
# Cloudflare Pages Free allows 20.000 files; build keeps a margin (§13, D09).
MAX_FILES = 19000
RELATED = 4
NEWS_DAYS = 2
NEWS_MAX = 1000


class BuildError(Exception):
    pass


def published(articles):
    """Published articles, newest first (ties by key, so the order is stable)."""
    items = [a for a in articles if a.get("status") == "published" and a.get("date_published")]
    items.sort(key=lambda a: a["key"])
    items.sort(key=lambda a: datetime.datetime.fromisoformat(a["date_published"]), reverse=True)
    return items


def related(article, articles):
    """Up to 4 newest articles of the same tema, then of the same ámbito."""
    same_tema = [a for a in articles if a["tema"] == article["tema"]]
    same_ambito = [a for a in articles if a["ambito"] == article["ambito"]]
    picked = []
    for a in same_tema + same_ambito:
        if a["key"] != article["key"] and a not in picked:
            picked.append(a)
    return picked[:RELATED]


def _modified(article):
    return datetime.datetime.fromisoformat(article.get("date_modified") or article["date_published"])


def _lastmod(articles):
    """Newest modification of `articles` (ISO), or the build time if there are none."""
    if not articles:
        return fmt.iso(fmt.now_madrid())
    latest = max(articles, key=_modified)
    return latest.get("date_modified") or latest["date_published"]


def news(articles):
    """Articles published in the last 2 days before the build, newest first (§10)."""
    since = fmt.now_madrid() - datetime.timedelta(days=NEWS_DAYS)
    recent = [
        a for a in articles if datetime.datetime.fromisoformat(a["date_published"]) >= since
    ]
    return recent[:NEWS_MAX]


def _index(path):
    """URL path -> file inside the output directory (each URL is an index.html)."""
    path = path.strip("/")
    return f"{path}/index.html" if path else "index.html"


def build(content_dir, out_dir, config, base_url=None):
    """Empty and rebuild `out_dir`; return the number of files written."""
    if base_url:
        config = copy.deepcopy(config)
        config["site"]["base_url"] = base_url
    credits = images.load_credits(ROOT)
    articles = published(store.load_articles(content_dir))

    pub_id = templates.publisher_id(config)
    head_extra = templates.adsense_script(pub_id) if pub_id else ""

    pages = {"index.html": templates.front_page(articles, credits, config, head_extra)}
    entries = [("/", _lastmod(articles))]
    for slug, label, kind in taxonomy.SECTIONS:
        items = [a for a in articles if a[kind] == slug]
        total = max(1, math.ceil(len(items) / templates.PER_PAGE))
        for n in range(1, total + 1):
            chunk = items[(n - 1) * templates.PER_PAGE : n * templates.PER_PAGE]
            path = templates.section_path(slug, n)
            pages[_index(path)] = templates.section_page(
                slug, label, chunk, n, total, credits, config, head_extra
            )
            entries.append((path, _lastmod(chunk or articles)))
    og_image = templates.og_image(articles[:1], credits, config)
    for slug, label in templates.FIXED_PAGES:
        pages[_index(f"/{slug}/")] = templates.fixed_page(slug, label, config, og_image, head_extra)
        entries.append((f"/{slug}/", _lastmod(articles)))
    for article in articles:
        path = templates.article_path(article)
        pages[_index(path)] = templates.article_page(
            article, related(article, articles), credits, config, head_extra
        )
        entries.append((path, _lastmod([article])))
    pages["404.html"] = templates.not_found_page(config, og_image, head_extra)

    pages["sitemap.xml"] = templates.sitemap_xml(entries, config)
    pages["sitemap-news.xml"] = templates.news_sitemap_xml(news(articles), config)
    pages["robots.txt"] = templates.robots_txt(config)
    if pub_id:
        pages["ads.txt"] = templates.ads_txt(pub_id)

    used = set()
    for article in articles:
        img = templates.image_of(article, credits)
        if img:
            used.update([img["file"], img["file_small"]])

    count = len(pages) + len(used)
    if count > MAX_FILES:
        raise BuildError(
            f"build: {count} files for {out_dir}, more than the limit of {MAX_FILES} (contract §13)"
        )

    out = Path(out_dir).resolve()
    if ROOT.is_relative_to(out) or Path.cwd().resolve().is_relative_to(out):
        raise BuildError(f"build: refusing to empty {out_dir}, it contains the repository or the current directory")
    if out.exists():
        shutil.rmtree(out)
    for rel, text in pages.items():
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    img_dir = out / "assets" / "img"
    img_dir.mkdir(parents=True, exist_ok=True)
    for file in sorted(used):
        shutil.copyfile(ROOT / file, img_dir / Path(file).name)
    return count


def main(args):
    try:
        cfg = config_mod.load(args.config)
    except config_mod.ConfigError as e:
        print(e)
        return 2
    try:
        count = build(args.content, args.out, cfg, getattr(args, "base_url", None))
    except BuildError as e:
        print(e)
        return 1
    print(f"built {count} files in {args.out}")
    print("OK")
    return 0
