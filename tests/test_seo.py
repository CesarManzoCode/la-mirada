import argparse
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from lamirada import __main__ as cli
from lamirada import config, fmt, taxonomy
from lamirada.site import build, templates
from lamirada.verify import article, common, lighthouse

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "tests" / "fixtures" / "content"
CONFIG = ROOT / "config" / "site.toml"
LIGHTHOUSE = ROOT / "tests" / "fixtures" / "lighthouse"
NOW = datetime.datetime(2026, 11, 30, 10, 0, tzinfo=fmt.MADRID)
PUB_ID = "pub-1234567890123456"
SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
NEWS = "{http://www.google.com/schemas/sitemap-news/0.9}"
SITE_COMMANDS = ["sections", "article", "seo", "sitemap", "adsense"]


def write_config(path, publisher_id=PUB_ID, contact_email="redaccion@example.org"):
    text = CONFIG.read_text(encoding="utf-8")
    text = text.replace('publisher_id = ""', f'publisher_id = "{publisher_id}"', 1)
    text = text.replace('contact_email = ""', f'contact_email = "{contact_email}"', 1)
    text = text.replace('name = ""', 'name = "Titular de Prueba"', 1)
    text = text.replace('tax_id = ""', 'tax_id = "00000000T"', 1)
    text = text.replace('address = ""', 'address = "Calle Mayor 1, 28013 Madrid"', 1)
    path.write_text(text, encoding="utf-8")
    return path


def verify(name, site, cfg=CONFIG):
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main(["verify", name, "--site", str(site), "--config", str(cfg)])
    return code, out.getvalue()


class SeoBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.cfg = config.load(CONFIG)
        cls.ads_config = write_config(cls.dir / "site.toml")
        cls.ads_cfg = config.load(cls.ads_config)
        cls.site = cls.dir / "dist"
        cls.ads_site = cls.dir / "dist-ads"
        with mock.patch("lamirada.fmt.now_madrid", return_value=NOW):
            build.build(CONTENT, cls.site, cls.cfg)
            build.build(CONTENT, cls.ads_site, cls.ads_cfg)
        cls.published = build.published(
            [json.loads(p.read_text(encoding="utf-8")) for p in (CONTENT / "articles").glob("*/*/*.json")]
        )

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def article_url(self, a, cfg=None):
        return templates.absolute(cfg or self.cfg, templates.article_path(a))

    def broken_copy(self, source):
        target = Path(tempfile.mkdtemp(dir=self.dir))
        shutil.rmtree(target)
        shutil.copytree(source, target)
        return target

    # Every command passes on the fixture build

    def test_site_commands_pass(self):
        for name in SITE_COMMANDS:
            code, out = verify(name, self.ads_site, self.ads_config)
            self.assertEqual(code, 0, f"{name}: {out}")
            self.assertEqual(out.strip(), "OK")
        for name in SITE_COMMANDS[:-1]:
            code, out = verify(name, self.site)
            self.assertEqual(code, 0, f"{name}: {out}")

    # Sitemaps and robots.txt

    def test_sitemap_has_every_url(self):
        root = ET.parse(self.site / "sitemap.xml").getroot()
        self.assertEqual(root.tag, f"{SM}urlset")
        locs = [u.findtext(f"{SM}loc") for u in root.findall(f"{SM}url")]
        self.assertEqual(len(locs), len(set(locs)))
        for a in self.published:
            self.assertIn(self.article_url(a), locs)
        base = self.cfg["site"]["base_url"].rstrip("/")
        self.assertIn(base + "/", locs)
        for slug, _, _ in taxonomy.SECTIONS:
            self.assertIn(f"{base}/{slug}/", locs)
        for slug, _ in templates.FIXED_PAGES:
            self.assertIn(f"{base}/{slug}/", locs)
        self.assertNotIn(f"{base}/404.html", locs)
        for url in root.findall(f"{SM}url"):
            self.assertTrue(common.is_aware_iso(url.findtext(f"{SM}lastmod")))
            self.assertNotIn("?", url.findtext(f"{SM}loc"))

    def test_news_sitemap(self):
        root = ET.parse(self.site / "sitemap-news.xml").getroot()
        self.assertEqual(root.tag, f"{SM}urlset")
        since = NOW - datetime.timedelta(days=2)
        expected = [
            self.article_url(a)
            for a in self.published
            if datetime.datetime.fromisoformat(a["date_published"]) >= since
        ]
        self.assertTrue(expected)
        self.assertLess(len(expected), len(self.published))
        urls = root.findall(f"{SM}url")
        self.assertEqual([u.findtext(f"{SM}loc") for u in urls], expected)
        for url in urls:
            news = url.find(f"{NEWS}news")
            self.assertEqual(news.findtext(f"{NEWS}publication/{NEWS}name"), "La Mirada")
            self.assertEqual(news.findtext(f"{NEWS}publication/{NEWS}language"), "es")
            self.assertTrue(common.is_aware_iso(news.findtext(f"{NEWS}publication_date")))
            self.assertTrue(news.findtext(f"{NEWS}title"))

    def test_robots(self):
        text = (self.site / "robots.txt").read_text(encoding="utf-8")
        base = self.cfg["site"]["base_url"].rstrip("/")
        self.assertIn("User-agent: *\nAllow: /\n", text)
        self.assertIn(f"Sitemap: {base}/sitemap.xml\n", text)
        self.assertIn(f"Sitemap: {base}/sitemap-news.xml\n", text)

    # AdSense

    def test_adsense_with_id(self):
        src = f"https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-{PUB_ID}"
        pages = common.html_pages(self.ads_site)
        self.assertTrue(pages)
        for path in pages:
            scripts = common.parse_page(path).head_scripts
            self.assertTrue(
                any(s.get("src") == src and "async" in s and s.get("crossorigin") == "anonymous" for s in scripts),
                path,
            )
        self.assertEqual(
            (self.ads_site / "ads.txt").read_text(encoding="utf-8"),
            f"google.com, {PUB_ID}, DIRECT, f08c47fec0942fa0\n",
        )

    def test_adsense_without_id(self):
        self.assertFalse((self.site / "ads.txt").exists())
        for path in common.html_pages(self.site):
            self.assertNotIn("adsbygoogle", path.read_text(encoding="utf-8"))
        code, out = verify("adsense", self.site)
        self.assertEqual(code, 77)
        self.assertIn("publisher_id", out)

    def test_malformed_id_is_ignored_by_build(self):
        cfg = config.load(write_config(self.dir / "bad.toml", publisher_id="pub-123"))
        out = self.dir / "dist-bad"
        build.build(CONTENT, out, cfg)
        self.assertFalse((out / "ads.txt").exists())
        self.assertNotIn("adsbygoogle", (out / "index.html").read_text(encoding="utf-8"))

    # Broken copies make each command fail

    def test_sections_fails_without_section_page(self):
        site = self.broken_copy(self.site)
        (site / "tribunales" / "index.html").unlink()
        code, out = verify("sections", site)
        self.assertEqual(code, 1)
        self.assertIn("tribunales/index.html: missing page", out)

    def test_article_fails_with_second_h1(self):
        site = self.broken_copy(self.site)
        page = common.article_pages(site)[0]
        html = page.read_text(encoding="utf-8")
        page.write_text(html.replace("</main>", "<h1>Otro titular</h1></main>", 1), encoding="utf-8")
        code, out = verify("article", site)
        self.assertEqual(code, 1)
        self.assertIn(f"{common.rel(site, page)}: 2 h1 elements", out)

    def test_seo_fails_with_relative_canonical(self):
        site = self.broken_copy(self.site)
        page = site / "contratos" / "index.html"
        html = page.read_text(encoding="utf-8")
        base = self.cfg["site"]["base_url"].rstrip("/")
        page.write_text(
            html.replace(f'<link rel="canonical" href="{base}/contratos/">', '<link rel="canonical" href="/contratos/">'),
            encoding="utf-8",
        )
        code, out = verify("seo", site)
        self.assertEqual(code, 1)
        self.assertIn("contratos/index.html: canonical is not absolute", out)

    def test_seo_fails_without_date_modified(self):
        site = self.broken_copy(self.site)
        page = common.article_pages(site)[0]
        html = page.read_text(encoding="utf-8")
        broken = re.sub(r'"dateModified": "[^"]*", ', "", html, count=1)
        self.assertNotEqual(broken, html)
        page.write_text(broken, encoding="utf-8")
        code, out = verify("seo", site)
        self.assertEqual(code, 1)
        self.assertIn(f"{common.rel(site, page)}: NewsArticle without dateModified", out)

    def test_sitemap_fails_with_query(self):
        site = self.broken_copy(self.site)
        path = site / "sitemap.xml"
        path.write_text(path.read_text(encoding="utf-8").replace("</loc>", "?utm=x</loc>", 1), encoding="utf-8")
        code, out = verify("sitemap", site)
        self.assertEqual(code, 1)
        self.assertIn("URL with '?'", out)

    def test_sitemap_fails_without_article(self):
        site = self.broken_copy(self.site)
        a = self.published[0]
        path = site / "sitemap.xml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(self.article_url(a), self.article_url(a) + "x"), encoding="utf-8")
        code, out = verify("sitemap", site)
        self.assertEqual(code, 1)
        self.assertIn(f"missing article {templates.article_path(a)}", out)

    def test_adsense_fails_without_legal_page(self):
        site = self.broken_copy(self.ads_site)
        (site / "aviso-legal" / "index.html").unlink()
        code, out = verify("adsense", site, self.ads_config)
        self.assertEqual(code, 1)
        self.assertIn("aviso-legal/index.html: missing page", out)

    def test_adsense_fails_without_contact_email(self):
        cfg = write_config(self.dir / "no-mail.toml", contact_email="")
        code, out = verify("adsense", self.ads_site, cfg)
        self.assertEqual(code, 1)
        self.assertIn("site.contact_email is empty", out)

    def test_adsense_fails_without_script(self):
        code, out = verify("adsense", self.site, self.ads_config)
        self.assertEqual(code, 1)
        self.assertIn("ads.txt: missing", out)
        self.assertIn("index.html: no AdSense script in head", out)


class CommonTest(unittest.TestCase):
    def test_parser(self):
        html = (
            '<html><head><title>T</title><meta name="description" content="D">'
            '<meta property="og:title" content="O"><link rel="canonical" href="https://x.es/a/">'
            '<script async src="https://s.example/a.js"></script>'
            '<script type="application/ld+json">{"@type": "NewsArticle"}</script></head>'
            '<body><h1>A</h1><time datetime="2026-11-30T09:00:00+01:00">hoy</time>'
            '<figure><img src="a.jpg" alt="Foto"><figcaption>Foto: <a href="https://c.org">X</a></figcaption></figure>'
            '<script src="https://s.example/b.js"></script></body></html>'
        )
        page = common.PageParser()
        page.feed(html)
        self.assertEqual(page.title, "T")
        self.assertEqual(page.meta_name["description"], "D")
        self.assertEqual(page.meta_property["og:title"], "O")
        self.assertEqual(page.canonicals, ["https://x.es/a/"])
        self.assertEqual(page.h1_count, 1)
        self.assertEqual(page.times, ["2026-11-30T09:00:00+01:00"])
        self.assertEqual(page.figures, [{"images": ["Foto"], "caption": "Foto: X"}])
        self.assertEqual(page.links, ["https://c.org"])
        self.assertEqual([s["src"] for s in page.head_scripts], ["https://s.example/a.js"])
        self.assertEqual(page.json_ld, ['{"@type": "NewsArticle"}'])

    def test_aware_iso(self):
        self.assertTrue(common.is_aware_iso("2026-11-30T09:00:00+01:00"))
        self.assertTrue(common.is_aware_iso("2026-11-30T08:00:00Z"))
        self.assertFalse(common.is_aware_iso("2026-11-30T09:00:00"))
        self.assertFalse(common.is_aware_iso("2026-11-30"))
        self.assertFalse(common.is_aware_iso("ayer"))

    def test_official_domains(self):
        self.assertTrue(article.is_official("https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1"))
        self.assertTrue(article.is_official("https://contrataciondelestado.es/wps/poc?uri=x"))
        self.assertTrue(article.is_official("https://www.infosubvenciones.es/bdnstrans/GE/es/convocatorias/1"))
        self.assertTrue(article.is_official("https://pap.hacienda.gob.es/bdnstrans/"))
        self.assertFalse(article.is_official("https://boe.es.example.com/"))
        self.assertFalse(article.is_official("https://notboe.es/"))
        self.assertFalse(article.is_official("/metodologia/"))


def lighthouse_args(report_dir):
    return argparse.Namespace(
        config=str(CONFIG), content=str(CONTENT), out="dist", site="dist", report_dir=str(report_dir)
    )


class LighthouseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_chromium_is_77(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("CHROME_PATH", None)
            with mock.patch("lamirada.verify.lighthouse.shutil.which", return_value=None):
                with redirect_stdout(io.StringIO()) as out:
                    code = lighthouse.main(lighthouse_args(self.dir))
        self.assertEqual(code, 77)
        self.assertIn("Chromium", out.getvalue())

    def test_no_npx_is_77(self):
        with mock.patch.object(lighthouse, "find_chrome", return_value="/usr/bin/chromium"):
            with mock.patch("lamirada.verify.lighthouse.shutil.which", return_value=None):
                with redirect_stdout(io.StringIO()) as out:
                    code = lighthouse.main(lighthouse_args(self.dir))
        self.assertEqual(code, 77)
        self.assertIn("npx", out.getvalue())

    def run_with(self, fixtures):
        """Run main with a fake Lighthouse that writes `fixtures[name]` as each report."""
        calls = []

        def fake_run(cmd, env=None, **kwargs):
            output = Path(next(c for c in cmd if c.startswith("--output-path=")).split("=", 1)[1])
            calls.append((cmd, env))
            shutil.copyfile(LIGHTHOUSE / fixtures[output.stem], output)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        report_dir = self.dir / "reports"
        with mock.patch.object(lighthouse, "find_chrome", return_value="/usr/bin/chromium"):
            with mock.patch("lamirada.verify.lighthouse.shutil.which", return_value="/usr/bin/npx"):
                with mock.patch("lamirada.verify.lighthouse.subprocess.run", side_effect=fake_run):
                    with redirect_stdout(io.StringIO()) as out:
                        code = lighthouse.main(lighthouse_args(report_dir))
        return code, out.getvalue(), calls, report_dir

    def test_scores_from_reports(self):
        code, out, calls, report_dir = self.run_with({"home": "home.json", "article": "article.json"})
        self.assertEqual(code, 1, out)
        self.assertIn("home: performance 0.98", out)
        self.assertIn("article: accessibility 0.93", out)
        self.assertIn("article: accessibility 0.93 < 0.95", out)
        self.assertNotIn("article: performance 0.91 <", out)
        self.assertNotIn("home: seo 1.00 <", out)
        self.assertTrue((report_dir / "home.json").is_file())
        self.assertTrue((report_dir / "article.json").is_file())

        self.assertEqual(len(calls), 2)
        newest = build.published(
            [json.loads(p.read_text(encoding="utf-8")) for p in (CONTENT / "articles").glob("*/*/*.json")]
        )[0]
        (home_cmd, env), (article_cmd, _) = calls
        self.assertEqual(home_cmd[:3], ["/usr/bin/npx", "--yes", "lighthouse@13.6.0"])
        self.assertRegex(home_cmd[3], r"^http://127\.0\.0\.1:[0-9]+/$")
        self.assertTrue(article_cmd[3].endswith(templates.article_path(newest)))
        self.assertIn("--form-factor=mobile", home_cmd)
        self.assertIn("--only-categories=performance,accessibility,seo", home_cmd)
        self.assertIn("--blocked-url-patterns=*googlesyndication.com*", home_cmd)
        self.assertIn("--blocked-url-patterns=*doubleclick.net*", home_cmd)
        self.assertEqual(env["CHROME_PATH"], "/usr/bin/chromium")

    def test_all_scores_pass(self):
        code, out, _, _ = self.run_with({"home": "home.json", "article": "home.json"})
        self.assertEqual(code, 0, out)
        self.assertTrue(out.strip().endswith("OK"))

    def test_evaluate(self):
        home = json.loads((LIGHTHOUSE / "home.json").read_text(encoding="utf-8"))
        scores, failures = lighthouse.evaluate("home", home)
        self.assertEqual(failures, [])
        self.assertEqual(scores, ["home: performance 0.98", "home: accessibility 1.00", "home: seo 1.00"])
        home["configSettings"]["formFactor"] = "desktop"
        home["categories"]["seo"]["score"] = None
        _, failures = lighthouse.evaluate("home", home)
        self.assertIn("home: form factor is desktop, expected mobile", failures)
        self.assertIn("home: seo has no score", failures)


if __name__ == "__main__":
    unittest.main()
