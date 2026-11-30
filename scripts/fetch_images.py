"""One-off download of section images from Wikimedia Commons (contract D13, [R29]).

Usage: python3 scripts/fetch_images.py [--root DIR]

For each tema, runs the fixed searches below against the Commons API and takes
the first usable result of each: a landscape JPEG at least 1200 px wide with
an allowed license and a readable author. Downloads its large and small thumbnails to
assets/img/ and writes assets/img/credits.json. One request at a time. `alt`
is left empty: it is written by hand after reviewing each photo.

Commons only serves standard thumbnail widths: 1200 and 800 px answer HTTP 400
(observed 30 nov 2026), so the closest standard widths, 1280 and 960, are used.
"""

import argparse
import html.parser
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = (
    "LaMiradaImageFetcher/1.0 (https://la-mirada.pages.dev; "
    "one-off download of section images)"
)
MIN_WIDTH = 1200
BIG = 1280
SMALL = 960
SEARCH_LIMIT = 20
PAUSE_SECONDS = 1.0

QUERIES = {
    "politica": [
        "Columnas y fachada del Congreso de los Diputados",
        "Senado fachada Madrid",
        "Congreso de los Diputados leones",
    ],
    "administracion": [
        "Ministerio de Agricultura Madrid Palacio de Fomento",
        "Palacio de Cibeles Madrid",
    ],
    "gasto-publico": [
        "Tribunal de Cuentas del Reino Madrid",
        "Edificio del Banco de España en Madrid",
        "Real Casa de la Aduana Madrid",
    ],
    "contratos": [
        "Viaducto autovía",
        "Viaducto en las obras SE-40",
        "Puente de la Constitución de 1812 Cádiz",
    ],
    "subvenciones": [
        "Casa Consistorial plaza mayor España",
        "Palacio de la Diputación Provincial España",
        "Ayuntamiento fachada España",
    ],
    "tribunales": [
        "Fachada Tribunal Supremo de Espana Madrid",
        "Exterior Tribunal Constitucional Madrid",
        "Tribunal Superior de Justicia fachada",
    ],
}

# Files discarded after looking at them (people, logos, misleading text).
EXCLUDE = {
    "File:Senado-Madrid Fachada (día puertas abiertas).JPG",
    "File:Edificio del Banco de España en Madrid 1.jpg",
    "File:Plaza Mayor - Casa Consistorial (Salamanca).jpg",
    "File:Exterior - Tribunal Constitucional - Madrid 06.jpg",
    "File:Edificio del Banco de España en Madrid 3.jpg",
}

LICENSE_RE = re.compile(r"^(CC0|Public domain|CC BY(-SA)? \d\.\d( [a-z]{2})?)$")


def license_allowed(name):
    return bool(LICENSE_RE.match((name or "").strip()))


class _TextExtractor(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("style", "script") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def clean_html(value):
    """Plain text of an extmetadata HTML value, whitespace collapsed."""
    parser = _TextExtractor()
    parser.feed(value or "")
    parser.close()
    return " ".join("".join(parser.parts).split())


def _meta(info, name):
    return (info.get("extmetadata", {}).get(name) or {}).get("value", "")


def candidates(response):
    """Usable images of one API response, in search order.

    Each item: title, thumb_url (BIG px, no query string), license,
    license_url, author, source_url, description.
    """
    pages = response.get("query", {}).get("pages", [])
    pages = sorted(pages, key=lambda p: p.get("index", 0))
    out = []
    for page in pages:
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        if info.get("mime") != "image/jpeg" or info.get("width", 0) < MIN_WIDTH:
            continue
        if info["width"] <= info.get("height", 0):
            continue
        license_name = _meta(info, "LicenseShortName").strip()
        if not license_allowed(license_name):
            continue
        license_url = _meta(info, "LicenseUrl").strip()
        if license_name.startswith("CC BY") and not license_url:
            continue
        author = clean_html(_meta(info, "Artist"))
        if not author or author.startswith(("No machine-readable", "Unknown author")):
            continue
        thumb = urllib.parse.urlsplit(info.get("thumburl") or info["url"])
        out.append(
            {
                "title": page["title"],
                "thumb_url": thumb._replace(query="").geturl(),
                "license": license_name,
                "license_url": license_url,
                "author": author,
                "source_url": info.get("descriptionurl", ""),
                "description": clean_html(_meta(info, "ImageDescription")),
            }
        )
    return out


SOF_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def jpeg_size(data):
    """(width, height) from the SOF marker of a JPEG byte string."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise ValueError("bad JPEG marker")
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = int.from_bytes(data[i + 2 : i + 4], "big")
        if marker in SOF_MARKERS:
            height = int.from_bytes(data[i + 5 : i + 7], "big")
            width = int.from_bytes(data[i + 7 : i + 9], "big")
            return width, height
        i += 2 + length
    raise ValueError("no SOF marker")


def _get(url):
    time.sleep(PAUSE_SECONDS)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def search(query):
    params = {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": "6",
        "gsrlimit": str(SEARCH_LIMIT),
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|size|mime",
        "iiurlwidth": str(BIG),
        "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|AttributionRequired|ImageDescription",
    }
    return json.loads(_get(API + "?" + urllib.parse.urlencode(params)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    root = Path(args.root)
    img_dir = root / "assets" / "img"
    img_dir.mkdir(parents=True, exist_ok=True)
    credits = []
    seen = set()
    for tema, queries in QUERIES.items():
        n = 0
        for query in queries:
            for cand in candidates(search(query)):
                big_marker = f"/{BIG}px-"
                if cand["title"] in seen | EXCLUDE or big_marker not in cand["thumb_url"]:
                    continue
                seen.add(cand["title"])
                n += 1
                img_id = f"{tema}-{n}"
                big = _get(cand["thumb_url"])
                small = _get(cand["thumb_url"].replace(big_marker, f"/{SMALL}px-"))
                width, height = jpeg_size(big)
                jpeg_size(small)
                file = f"assets/img/{img_id}-{BIG}.jpg"
                file_small = f"assets/img/{img_id}-{SMALL}.jpg"
                (root / file).write_bytes(big)
                (root / file_small).write_bytes(small)
                credits.append(
                    {
                        "id": img_id,
                        "tema": tema,
                        "file": file,
                        "file_small": file_small,
                        "width": width,
                        "height": height,
                        "alt": "",
                        "author": cand["author"],
                        "license": cand["license"],
                        "license_url": cand["license_url"],
                        "source_url": cand["source_url"],
                    }
                )
                print(f"{img_id}: {cand['title']} | {cand['license']} | {cand['description'][:120]}")
                break
    (img_dir / "credits.json").write_text(
        json.dumps(credits, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
