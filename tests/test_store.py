import contextlib
import datetime
import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lamirada import __main__ as cli
from lamirada import fmt, store, taxonomy

NOW = datetime.datetime(2026, 11, 30, 9, 20, 0, 123456, tzinfo=fmt.MADRID)


def sample_record():
    return {
        "key": "placsp:21025325",
        "source": "placsp",
        "source_url": "https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion&idEvl=x",
        "source_urls": ["https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion&idEvl=x"],
        "organismo": "Ayuntamiento de Móstoles",
        "fecha": "2026-11-18",
        "ambito": "local",
        "tema": "contratos",
        "title": "Adjudicación del servicio de limpieza viaria en Móstoles (Año 2027)",
        "facts": {
            "organismo": "Ayuntamiento de Móstoles",
            "importe": 182059.39,
            "importe_texto": "182.059,39 euros",
        },
        "text": "",
    }


class SlugTest(unittest.TestCase):
    def test_slugify_removes_accents_and_symbols(self):
        self.assertEqual(
            store.slugify("Adjudicación  del Ñandú: ¿Año 2027?"), "adjudicacion-del-nandu-ano-2027"
        )

    def test_make_slug_is_stable_with_key_suffix(self):
        title = "Adjudicación del servicio de limpieza viaria en Móstoles"
        key = "placsp:21025325"
        slug = store.make_slug(title, key)
        self.assertEqual(slug, store.make_slug(title, key))
        suffix = hashlib.sha256(key.encode()).hexdigest()[:6]
        self.assertTrue(slug.endswith("-" + suffix))
        self.assertTrue(slug.startswith("adjudicacion-del-servicio"))
        self.assertRegex(slug, r"^[a-z0-9-]+$")
        self.assertNotEqual(slug, store.make_slug(title, "placsp:1"))

    def test_make_slug_truncates_title(self):
        slug = store.make_slug("palabra " * 40, "boe:BOE-A-2026-1")
        self.assertLessEqual(len(slug), 80 + 1 + 6)
        self.assertNotIn("--", slug)


class FingerprintTest(unittest.TestCase):
    def test_stable_and_key_order_independent(self):
        a = store.fingerprint({"a": 1, "b": "x"}, "texto")
        b = store.fingerprint({"b": "x", "a": 1}, "texto")
        self.assertEqual(a, b)
        self.assertRegex(a, r"^[0-9a-f]{64}$")
        self.assertNotEqual(a, store.fingerprint({"a": 2, "b": "x"}, "texto"))
        self.assertNotEqual(a, store.fingerprint({"a": 1, "b": "x"}, "otro"))


class ArticleStoreTest(unittest.TestCase):
    def test_new_article_fields(self):
        art = store.new_article(sample_record(), NOW)
        self.assertEqual(art["status"], "pending")
        self.assertEqual(art["created_at"], "2026-11-30T09:20:00+01:00")
        self.assertEqual(art["fecha_documento"], "2026-11-18")
        self.assertEqual(art["fingerprint"], store.fingerprint(art["facts"], art["text"]))
        self.assertIsNone(art["date_published"])
        self.assertIsNone(art["rejection"])
        self.assertEqual(art["body"], [])

    def test_save_and_load(self):
        art = store.new_article(sample_record(), NOW)
        other = dict(store.new_article(sample_record(), NOW), key="boe:BOE-A-2026-1", slug="otro-abcdef")
        with tempfile.TemporaryDirectory() as tmp:
            path = store.save_article(tmp, art)
            store.save_article(tmp, other)
            self.assertEqual(path, Path(tmp) / "articles" / "2026" / "11" / f"{art['slug']}.json")
            raw = path.read_text(encoding="utf-8")
            self.assertTrue(raw.endswith("}\n"))
            self.assertIn("Móstoles", raw)
            loaded = store.load_articles(tmp)
            self.assertEqual([a["key"] for a in loaded], ["boe:BOE-A-2026-1", "placsp:21025325"])
            self.assertEqual(store.by_key(loaded)["placsp:21025325"], art)

    def test_load_missing_dir_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(store.load_articles(Path(tmp) / "nope"), [])
            self.assertEqual(store.load_state(Path(tmp) / "nope"), {})

    def test_save_identical_does_not_touch_file(self):
        art = store.new_article(sample_record(), NOW)
        with tempfile.TemporaryDirectory() as tmp:
            path = store.save_article(tmp, art)
            os.utime(path, ns=(1_000_000_000, 1_000_000_000))
            store.save_article(tmp, dict(art))
            self.assertEqual(path.stat().st_mtime_ns, 1_000_000_000)
            store.save_article(tmp, dict(art, status="published"))
            self.assertNotEqual(path.stat().st_mtime_ns, 1_000_000_000)

    def test_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store.save_state(tmp, {"placsp_last_updated": "2026-11-30T08:00:00+01:00"})
            self.assertEqual(
                store.load_state(tmp), {"placsp_last_updated": "2026-11-30T08:00:00+01:00"}
            )


class FmtTest(unittest.TestCase):
    def test_euros_texto(self):
        self.assertEqual(fmt.euros_texto(182059.39), "182.059,39 euros")
        self.assertEqual(fmt.euros_texto(80000), "80.000 euros")
        self.assertEqual(fmt.euros_texto(1500.5), "1.500,50 euros")
        self.assertEqual(fmt.euros_texto(999), "999 euros")

    def test_fecha_texto(self):
        self.assertEqual(fmt.fecha_texto(datetime.date(2026, 11, 27)), "27 de noviembre de 2026")
        self.assertEqual(fmt.fecha_texto(datetime.date(2026, 1, 5)), "5 de enero de 2026")

    def test_parse_date(self):
        expected = datetime.date(2026, 11, 27)
        for s in ("2026-11-27", "20261127", "27/11/2026"):
            self.assertEqual(fmt.parse_date(s), expected)
        with self.assertRaises(ValueError):
            fmt.parse_date("27-11-2026")

    def test_iso_and_now(self):
        self.assertEqual(fmt.iso(NOW), "2026-11-30T09:20:00+01:00")
        self.assertIsNotNone(fmt.now_madrid().utcoffset())
        with self.assertRaises(ValueError):
            fmt.iso(datetime.datetime(2026, 11, 30))


class TaxonomyTest(unittest.TestCase):
    def test_sections_order(self):
        self.assertEqual(
            [s[0] for s in taxonomy.SECTIONS],
            ["nacional", "autonomico", "local", "politica", "administracion",
             "gasto-publico", "contratos", "subvenciones", "tribunales"],
        )
        self.assertEqual(taxonomy.SECTIONS[1], ("autonomico", "Autonómico", "ambito"))
        self.assertEqual(taxonomy.SECTIONS[5], ("gasto-publico", "Gasto público", "tema"))


class CliTest(unittest.TestCase):
    def run_cli(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(argv)
        return code, out.getvalue()

    def test_missing_module_exits_2(self):
        with mock.patch.dict(cli.MODULES, {"ingest": "lamirada.no_such_module"}):
            code, out = self.run_cli(["ingest"])
        self.assertEqual(code, 2)
        self.assertEqual(out.strip(), "not implemented: ingest")

    def test_dispatch_returns_main_exit_code(self):
        fake = mock.Mock()
        fake.main.return_value = 77
        with mock.patch("importlib.import_module", return_value=fake):
            code, _ = self.run_cli(["verify", "seo", "--out", "x"])
        self.assertEqual(code, 77)
        args = fake.main.call_args.args[0]
        self.assertEqual(args.site, "x")
        self.assertEqual(args.config, "config/site.toml")

    def test_unknown_verify_name_is_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["verify", "nope"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
