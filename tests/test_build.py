import argparse
import datetime
import io
import json
import re
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from lamirada import config, fmt, store, taxonomy
from lamirada.site import build, templates

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "tests" / "fixtures" / "content"
CONFIG = ROOT / "config" / "site.toml"
FIXED = ["aviso-legal", "privacidad", "cookies", "sobre-nosotros", "contacto", "metodologia"]
OFFICIAL = (
    "boe.es",
    "contrataciondelestado.es",
    "contrataciondelsectorpublico.gob.es",
    "infosubvenciones.es",
    "pap.hacienda.gob.es",
)
NOW = datetime.datetime(2026, 11, 30, 10, 0, tzinfo=fmt.MADRID)


def fixture_articles():
    return [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((CONTENT / "articles").glob("*/*/*.json"))
    ]


def page_path(out, article):
    return Path(out) / templates.article_path(article).strip("/") / "index.html"


class FixtureBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "dist"
        cls.cfg = config.load(CONFIG)
        cls.articles = fixture_articles()
        cls.published = [a for a in cls.articles if a["status"] == "published"]
        with mock.patch("lamirada.fmt.now_madrid", return_value=NOW):
            cls.count = build.build(CONTENT, cls.out, cls.cfg)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    def test_fixture_has_every_status(self):
        statuses = {a["status"] for a in self.articles}
        self.assertEqual(statuses, {"published", "pending", "rejected"})

    def test_count_is_number_of_files(self):
        files = [p for p in self.out.rglob("*") if p.is_file()]
        self.assertEqual(self.count, len(files))

    def test_front_page(self):
        html = self.read("index.html")
        newest = build.published(self.published)[0]
        self.assertIn(templates.article_path(newest), html)
        self.assertIn('fetchpriority="high"', html)

    def test_nine_sections(self):
        self.assertEqual(len(taxonomy.SECTIONS), 9)
        for slug, label, kind in taxonomy.SECTIONS:
            html = self.read(f"{slug}/index.html")
            self.assertIn(f"<h1>{label}</h1>", html)
            for a in self.published:
                if a[kind] == slug:
                    self.assertIn(templates.article_path(a), html)
            self.assertFalse((self.out / slug / "pagina").exists())

    def test_one_page_per_published_article(self):
        for a in self.published:
            path = page_path(self.out, a)
            self.assertTrue(path.is_file(), path)
            d = datetime.datetime.fromisoformat(a["date_published"])
            self.assertEqual(
                path.parent.relative_to(self.out).as_posix(),
                f"{d.year:04d}/{d.month:02d}/{d.day:02d}/{a['slug']}",
            )
        pages = [p for p in self.out.glob("[0-9][0-9][0-9][0-9]/*/*/*/index.html")]
        self.assertEqual(len(pages), len(self.published))

    def test_no_page_for_pending_or_rejected(self):
        hidden = [a for a in self.articles if a["status"] != "published"]
        self.assertTrue(hidden)
        for a in hidden:
            self.assertEqual(list(self.out.rglob(a["slug"])), [])
            for p in self.out.rglob("*.html"):
                self.assertNotIn(a["slug"], p.read_text(encoding="utf-8"))

    def test_fixed_pages_and_404(self):
        for slug in FIXED:
            html = self.read(f"{slug}/index.html")
            self.assertEqual(html.count("<h1"), 1)
        self.assertIn("Página no encontrada", self.read("404.html"))
        legal = self.read("aviso-legal/index.html")
        if not self.cfg["owner"]["name"].strip():
            self.assertIn("pendiente de configurar", legal)
        self.assertIn("Google", self.read("privacidad/index.html"))
        self.assertIn("consentimiento", self.read("cookies/index.html"))

    def test_common_layout(self):
        base = self.cfg["site"]["base_url"].rstrip("/")
        for p in self.out.rglob("*.html"):
            html = p.read_text(encoding="utf-8")
            self.assertTrue(html.startswith("<!doctype html>"), p)
            self.assertIn('<html lang="es">', html)
            self.assertIn('<meta charset="utf-8">', html)
            self.assertIn('name="viewport"', html)
            self.assertIn('href="#contenido">Saltar al contenido</a>', html)
            self.assertIn('<main id="contenido"', html)
            self.assertIn("<svg", html)
            self.assertIn("CC BY 4.0", html)
            self.assertRegex(html, r"<title>[^<]+</title>")
            self.assertRegex(html, r'<meta name="description" content="[^"]+">')
            self.assertIn('<meta name="twitter:card" content="summary_large_image">', html)
            self.assertIn('<meta property="og:locale" content="es_ES">', html)
            canonical = re.search(r'<link rel="canonical" href="([^"]+)">', html).group(1)
            self.assertTrue(canonical.startswith(base + "/"), canonical)
            for slug in FIXED:
                self.assertIn(f'href="/{slug}/"', html)
            for script in re.findall(r"<script[^>]*>", html):
                self.assertEqual(script, '<script type="application/ld+json">')
        self.assertIn(
            '<meta name="robots" content="index, follow, max-image-preview:large">',
            self.read("index.html"),
        )

    def test_og_type(self):
        self.assertIn('<meta property="og:type" content="website">', self.read("index.html"))
        self.assertIn('<meta property="og:type" content="website">', self.read("contratos/index.html"))
        html = page_path(self.out, self.published[0]).read_text(encoding="utf-8")
        self.assertIn('<meta property="og:type" content="article">', html)

    def test_article_pages(self):
        for a in self.published:
            html = page_path(self.out, a).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r"<h1[\s>]", html)), 1)
            times = re.findall(r'<time datetime="([^"]+)"', html)
            self.assertIn(a["date_published"], times)
            parsed = datetime.datetime.fromisoformat(a["date_published"])
            self.assertIsNotNone(parsed.utcoffset())
            img = re.search(r'<figure class="hero"><img ([^>]+)>', html).group(1)
            self.assertRegex(img, r'alt="[^"]+"')
            self.assertRegex(img, r'srcset="[^"]+ 960w, [^"]+ 1280w"')
            self.assertRegex(img, r'width="\d+" height="\d+"')
            self.assertRegex(html, r"<figcaption>Foto: <a href=\"https://commons\.wikimedia\.org/")
            self.assertIn("Wikimedia Commons", html)
            hrefs = re.findall(r'href="(https://[^"]+)"', html)
            hosts = {h.split("/")[2] for h in hrefs}
            self.assertTrue(any(h == d or h.endswith("." + d) for h in hosts for d in OFFICIAL))
            self.assertIn(f'href="{a["source_url"].replace("&", "&amp;")}"', html)
            self.assertIn("Ficha del documento", html)
            self.assertIn("Artículo elaborado automáticamente a partir de documentos públicos oficiales", html)
            self.assertIn('href="/metodologia/"', html)
            self.assertEqual(html.count('class="ad-slot"'), 2)

    def test_boe_attribution(self):
        boe = [a for a in self.published if a["source"] == "boe"]
        self.assertTrue(boe)
        html = page_path(self.out, boe[0]).read_text(encoding="utf-8")
        self.assertIn(
            'Basado en datos de la <a href="https://www.boe.es">Agencia Estatal Boletín Oficial del Estado</a>',
            html,
        )

    def test_facts_use_texto_amounts(self):
        a = next(a for a in self.published if a["source"] == "placsp")
        html = page_path(self.out, a).read_text(encoding="utf-8")
        self.assertIn(a["facts"]["importe_adjudicado_sin_iva_texto"], html)
        self.assertIn("Importe adjudicado sin IVA", html)
        self.assertNotIn(f"<td>{a['facts']['importe_adjudicado_sin_iva']}</td>", html)

    def test_json_ld(self):
        base = self.cfg["site"]["base_url"].rstrip("/")
        for a in self.published:
            html = page_path(self.out, a).read_text(encoding="utf-8")
            raw = re.search(r'<script type="application/ld\+json">(.+?)</script>', html).group(1)
            data = json.loads(raw)
            self.assertEqual(data["@type"], "NewsArticle")
            self.assertLessEqual(len(data["headline"]), 110)
            self.assertTrue(data["image"][0].startswith(base + "/assets/img/"))
            self.assertTrue(data["image"][0].endswith("-1280.jpg"))
            self.assertEqual(data["datePublished"], a["date_published"])
            self.assertIn("dateModified", data)
            self.assertEqual(data["author"]["@type"], "Organization")
            self.assertEqual(data["author"]["url"], base + "/metodologia/")
            self.assertEqual(data["publisher"]["@type"], "Organization")
            self.assertEqual(data["mainEntityOfPage"]["@id"], base + templates.article_path(a))

    def test_only_used_images_copied(self):
        copied = {p.name for p in (self.out / "assets" / "img").iterdir()}
        self.assertTrue(copied)
        for name in copied:
            self.assertTrue((ROOT / "assets" / "img" / name).is_file())
        self.assertNotIn("credits.json", copied)
        for name in copied:
            stem = name.rsplit("-", 1)[0]
            self.assertTrue(
                any(stem.startswith(a["tema"]) for a in self.published), name
            )
        for p in self.out.rglob("*.html"):
            for src in re.findall(r'src="(/assets/img/[^"]+)"', p.read_text(encoding="utf-8")):
                self.assertTrue((self.out / src.lstrip("/")).is_file(), src)

    def test_css_inline_and_small(self):
        css = (ROOT / "lamirada" / "site" / "static" / "style.css").read_bytes()
        self.assertLessEqual(len(css), 14 * 1024)
        self.assertIn("<style>", self.read("index.html"))
        self.assertFalse(list(self.out.rglob("*.css")))
        self.assertFalse(list(self.out.rglob("*.js")))


class BuildOptionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cfg = config.load(CONFIG)

    def tearDown(self):
        self.tmp.cleanup()

    def test_base_url_override(self):
        out = self.dir / "out"
        build.build(CONTENT, out, self.cfg, base_url="http://127.0.0.1:8123")
        html = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="canonical" href="http://127.0.0.1:8123/">', html)
        self.assertNotIn(self.cfg["site"]["base_url"], html)
        self.assertEqual(self.cfg["site"]["base_url"], config.load(CONFIG)["site"]["base_url"])

    def test_main_base_url_and_exit_code(self):
        out = self.dir / "out"
        args = argparse.Namespace(
            config=str(CONFIG), content=str(CONTENT), out=str(out), base_url="http://localhost:9"
        )
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(build.main(args), 0)
        self.assertIn("OK", stdout.getvalue())
        self.assertIn("http://localhost:9/aviso-legal/", (out / "aviso-legal" / "index.html").read_text(encoding="utf-8"))

    def test_out_is_emptied(self):
        out = self.dir / "out"
        out.mkdir()
        (out / "stale.html").write_text("old", encoding="utf-8")
        build.build(CONTENT, out, self.cfg)
        self.assertFalse((out / "stale.html").exists())

    def test_deterministic(self):
        with mock.patch("lamirada.fmt.now_madrid", return_value=NOW):
            build.build(CONTENT, self.dir / "a", self.cfg)
            build.build(CONTENT, self.dir / "b", self.cfg)
        files_a = sorted(p.relative_to(self.dir / "a") for p in (self.dir / "a").rglob("*") if p.is_file())
        files_b = sorted(p.relative_to(self.dir / "b") for p in (self.dir / "b").rglob("*") if p.is_file())
        self.assertEqual(files_a, files_b)
        for rel in files_a:
            self.assertEqual((self.dir / "a" / rel).read_bytes(), (self.dir / "b" / rel).read_bytes(), rel)

    def test_headline_is_escaped(self):
        content = self.dir / "content"
        shutil.copytree(CONTENT, content)
        article = next(a for a in fixture_articles() if a["status"] == "published")
        article["headline"] = 'Ley <script>alert("x")</script> & más'
        store.save_article(content, article)
        out = self.dir / "out"
        build.build(content, out, self.cfg)
        html = page_path(out, article).read_text(encoding="utf-8")
        self.assertIn("<h1>Ley &lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; más</h1>", html)
        self.assertNotIn("<script>alert", html)
        for p in out.rglob("*.html"):
            self.assertNotIn("<script>alert", p.read_text(encoding="utf-8"))

    def test_pagination(self):
        content = self.dir / "content"
        template = next(a for a in fixture_articles() if a["source"] == "placsp" and a["status"] == "published")
        start = datetime.datetime(2026, 10, 1, 9, 0, tzinfo=fmt.MADRID)
        for i in range(35):
            a = dict(template)
            when = fmt.iso(start + datetime.timedelta(hours=i))
            a.update(
                key=f"placsp:{900000 + i}",
                slug=store.make_slug(f"Contrato sintetico {i}", f"placsp:{900000 + i}"),
                ambito="local",
                tema="contratos",
                created_at=when,
                date_published=when,
                date_modified=when,
                headline=f"Contrato sintético {i}",
            )
            store.save_article(content, a)
        out = self.dir / "out"
        build.build(content, out, self.cfg)
        for slug in ("contratos", "local"):
            first = (out / slug / "index.html").read_text(encoding="utf-8")
            second = (out / slug / "pagina" / "2" / "index.html").read_text(encoding="utf-8")
            self.assertEqual(first.count('<article class="card'), 30)
            self.assertEqual(second.count('<article class="card'), 5)
            self.assertIn(f'href="/{slug}/pagina/2/"', first)
            self.assertIn(f'href="/{slug}/"', second)
            self.assertIn(f'<link rel="canonical" href="{self.cfg["site"]["base_url"].rstrip("/")}/{slug}/pagina/2/">', second)
            self.assertFalse((out / slug / "pagina" / "1").exists())
            self.assertFalse((out / slug / "pagina" / "3").exists())
        self.assertIn("Contrato sintético 34", (out / "contratos" / "index.html").read_text(encoding="utf-8"))
        self.assertIn("Contrato sintético 0", (out / "contratos" / "pagina" / "2" / "index.html").read_text(encoding="utf-8"))

    def test_file_limit(self):
        out = self.dir / "out"
        with mock.patch.object(build, "MAX_FILES", 10):
            with self.assertRaises(build.BuildError):
                build.build(CONTENT, out, self.cfg)
            args = argparse.Namespace(config=str(CONFIG), content=str(CONTENT), out=str(out), base_url=None)
            with redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(build.main(args), 1)
            self.assertIn("limit of 10", stdout.getvalue())
        self.assertFalse((out / "index.html").exists())
        self.assertEqual(build.MAX_FILES, 19000)


if __name__ == "__main__":
    unittest.main()
