"""Articles stored as JSON in content/ (contract §3)."""

import datetime
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from lamirada.fmt import iso


def slugify(text):
    """Lowercase, no accents, only a-z, 0-9 and single hyphens."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def make_slug(title, key):
    suffix = hashlib.sha256(key.encode("utf-8")).hexdigest()[:6]
    base = slugify(title)[:80].strip("-")
    return f"{base}-{suffix}" if base else suffix


def fingerprint(facts, text):
    payload = json.dumps({"facts": facts, "text": text}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def new_article(record, now):
    """Build a pending article from an ingested Record; `now` is an aware datetime."""
    facts = dict(record["facts"])
    text = record["text"]
    return {
        "key": record["key"],
        "slug": make_slug(record["title"], record["key"]),
        "status": "pending",
        "source": record["source"],
        "source_url": record["source_url"],
        "source_urls": list(record["source_urls"]),
        "ambito": record["ambito"],
        "tema": record["tema"],
        "fecha_documento": record["fecha"],
        "facts": facts,
        "text": text,
        "fingerprint": fingerprint(facts, text),
        "created_at": iso(now),
        "date_published": None,
        "date_modified": None,
        "headline": "",
        "subheadline": "",
        "body": [],
        "writer": {"model": "", "prompt_version": "", "attempts": 0, "usage": {}},
        "rejection": None,
    }


def article_path(content_dir, article):
    created = datetime.datetime.fromisoformat(article["created_at"])
    return (
        Path(content_dir)
        / "articles"
        / f"{created.year:04d}"
        / f"{created.month:02d}"
        / f"{article['slug']}.json"
    )


def _dumps(data):
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def save_article(content_dir, article):
    """Write the article; an identical file on disk is left untouched."""
    path = article_path(content_dir, article)
    data = _dumps(article)
    if path.is_file() and path.read_text(encoding="utf-8") == data:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


def load_articles(content_dir):
    root = Path(content_dir) / "articles"
    if not root.is_dir():
        return []
    articles = [
        json.loads(p.read_text(encoding="utf-8")) for p in root.glob("*/*/*.json")
    ]
    return sorted(articles, key=lambda a: a["key"])


def by_key(articles):
    return {a["key"]: a for a in articles}


def load_state(content_dir):
    path = Path(content_dir) / "state.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(content_dir, state):
    path = Path(content_dir) / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dumps(state), encoding="utf-8")
