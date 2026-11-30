"""Section images and their credits from assets/img/credits.json (contract D13)."""

import hashlib
import json
from pathlib import Path


def load_credits(root="."):
    path = Path(root) / "assets" / "img" / "credits.json"
    return json.loads(path.read_text(encoding="utf-8"))


def choose(tema, key, credits):
    """Image of `tema` picked by sha256(key); None if the tema has none."""
    options = [img for img in credits if img["tema"] == tema]
    if not options:
        return None
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return options[int.from_bytes(digest, "big") % len(options)]


def credit_text(img):
    return f"Foto: {img['author']} / Wikimedia Commons, {img['license']}"
