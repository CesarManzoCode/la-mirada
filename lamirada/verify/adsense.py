"""verify adsense (contract §10, §12): with a publisher ID, /ads.txt has the
§10 line, every page loads the AdSense script in its head, the legal and contact
pages exist and the owner data is configured."""

from pathlib import Path

from lamirada import config as config_mod
from lamirada.site import templates
from lamirada.verify import common

SCRIPT_SRC = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-{}"
REQUIRED_PAGES = ("aviso-legal", "privacidad", "cookies", "sobre-nosotros", "contacto")


def main(args):
    try:
        cfg = config_mod.load(args.config)
    except config_mod.ConfigError as e:
        print(e)
        return 2
    pub_id = cfg["adsense"]["publisher_id"].strip()
    if not pub_id:
        print("adsense.publisher_id is empty: nothing to check")
        return 77
    site = Path(args.site)
    failures = []
    if not templates.PUBLISHER_ID.fullmatch(pub_id):
        failures.append(f"{args.config}: adsense.publisher_id is not pub- followed by 16 digits")
    if not cfg["site"]["contact_email"].strip():
        failures.append(f"{args.config}: site.contact_email is empty")
    for key in ("name", "tax_id", "address"):
        if not str(cfg["owner"][key]).strip():
            failures.append(f"{args.config}: owner.{key} is empty")

    line = f"google.com, {pub_id}, DIRECT, {templates.ADS_TXT_CERT}"
    ads = site / "ads.txt"
    if not ads.is_file():
        failures.append("ads.txt: missing")
    elif line not in [l.strip() for l in ads.read_text(encoding="utf-8").splitlines()]:
        failures.append(f"ads.txt: no line «{line}»")

    for slug in REQUIRED_PAGES:
        if not (site / slug / "index.html").is_file():
            failures.append(f"{slug}/index.html: missing page")

    src = SCRIPT_SRC.format(pub_id)
    pages = common.html_pages(site)
    if not pages:
        failures.append(f"{args.site}: no HTML pages")
    for path in pages:
        scripts = common.parse_page(path).head_scripts
        if not any(s.get("src") == src and "async" in s for s in scripts):
            failures.append(f"{common.rel(site, path)}: no AdSense script in head")
    return common.finish(failures)
