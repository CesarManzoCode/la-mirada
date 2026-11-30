import argparse
import contextlib
import datetime
import io
import tempfile
import unittest
from pathlib import Path

from lamirada import select, store
from lamirada.fmt import MADRID
from lamirada.verify import dedup

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "tests" / "fixtures" / "raw"
SITE_TOML = ROOT / "config" / "site.toml"

NOW = datetime.datetime(2026, 11, 30, 10, 0, tzinfo=MADRID)
CONFIG = {"ai": {"max_articles_per_day": 12}}


def record(key, source, ambito="nacional", title="Título", facts=None):
    return {
        "key": key,
        "source": source,
        "source_url": "https://www.boe.es/x",
        "source_urls": ["https://www.boe.es/x"],
        "organismo": "Organismo",
        "fecha": "2026-11-27",
        "ambito": ambito,
        "tema": None,
        "title": title,
        "facts": dict(facts or {}),
        "text": "",
    }


def boe(n, seccion, title, departamento="MINISTERIO DE HACIENDA", ambito="nacional"):
    return record(
        f"boe:BOE-A-2026-{n}",
        "boe",
        ambito,
        title,
        {"identificador": f"BOE-A-2026-{n}", "seccion": seccion, "departamento": departamento},
    )


def placsp(n, importe, ambito="local", estado="RES", adjudicatario="EMPRESA SL", nif="B12345678"):
    facts = {"estado": estado, "expediente": f"E{n}"}
    if adjudicatario:
        facts["adjudicatario"] = adjudicatario
        facts["adjudicatario_nif"] = nif
    if importe is not None:
        facts["importe_adjudicado_sin_iva"] = importe
        facts["importe_adjudicado_sin_iva_texto"] = f"{importe} euros"
    return record(f"placsp:{n}", "placsp", ambito, f"Contrato {n}", facts)


def conv(n, presupuesto, nivel1="ESTADO", ambito="nacional"):
    facts = {"numero_convocatoria": str(n), "nivel1": nivel1}
    if presupuesto is not None:
        facts["presupuesto_total"] = presupuesto
    return record(f"bdns:conv:{n}", "bdns", ambito, f"Convocatoria {n}", facts)


def conc(code, importe, nif="B12345678", nivel1="AUTONOMICA", ambito="autonomico"):
    juridica = nif[0] in "ABCDEFGHJNPQRSUVW"
    facts = {"codigo_concesion": code, "importe": importe, "nivel1": nivel1,
             "beneficiario_persona_juridica": juridica}
    if juridica:
        facts["beneficiario_nif"] = nif
    return record(f"bdns:conc:{code}", "bdns", ambito, f"Concesión {code}", facts)


def article(rec, tema, status="published", created_at="2026-11-01T09:00:00+01:00"):
    a = store.new_article({**rec, "tema": tema}, datetime.datetime.fromisoformat(created_at))
    a["status"] = status
    return a


def published_everywhere():
    """Published articles that cover the 9 sections, so step 2 of §5 picks nothing."""
    covering = [
        ("nacional", "politica"),
        ("autonomico", "administracion"),
        ("local", "gasto-publico"),
        ("nacional", "contratos"),
        ("nacional", "subvenciones"),
        ("nacional", "tribunales"),
    ]
    return [
        article(record(f"boe:OLD-{i}", "boe", ambito), tema)
        for i, (ambito, tema) in enumerate(covering)
    ]


class ClassifyTest(unittest.TestCase):
    def test_placsp_rules(self):
        self.assertEqual(select.classify(placsp(1, 100000, estado="ADJ")), "contratos")
        self.assertEqual(select.classify(placsp(2, 854144.15, estado="RES")), "contratos")
        self.assertIsNone(select.classify(placsp(3, 99999.99)))
        self.assertIsNone(select.classify(placsp(4, 500000, estado="PUB")))
        self.assertIsNone(select.classify(placsp(5, 500000, adjudicatario="")))
        self.assertIsNone(select.classify(placsp(6, None)))
        # ContractingPartyTypeCode 4, 5, 12 give no ámbito: not a candidate.
        self.assertIsNone(select.classify(placsp(7, 500000, ambito=None)))

    def test_boe_tribunales(self):
        self.assertEqual(
            select.classify(boe(1, "T", "Sala Primera. Sentencia 68/2026, de 19 de octubre")),
            "tribunales",
        )
        self.assertIsNone(select.classify(boe(2, "T", "Pleno. Auto 66/2026, de 20 de octubre")))

    def test_boe_gasto_publico(self):
        titles = [
            "Ley 5/2026, por la que se concede un crédito extraordinario",
            "Real Decreto-ley 3/2026, de suplemento de crédito",
            "Ley 1/2026, de Presupuestos Generales",
            "Real Decreto 9/2026, por el que se regula la concesión directa de una subvención",
        ]
        for title in titles:
            self.assertEqual(select.classify(boe(3, "1", title)), "gasto-publico", title)
        self.assertEqual(
            select.classify(boe(4, "3", "Orden de concesión directa de subvenciones")),
            "gasto-publico",
        )
        self.assertIsNone(select.classify(boe(5, "3", "Orden de concesión directa de premios")))
        self.assertIsNone(select.classify(boe(6, "2B", "Ley de Presupuestos")))

    def test_boe_politica(self):
        for title in ["Ley 7/2026, de 1 de diciembre", "Ley Orgánica 2/2026, de 3 de marzo",
                      "Real Decreto-ley 42/2026, de 24 de noviembre"]:
            self.assertEqual(select.classify(boe(7, "1", title)), "politica", title)
        self.assertEqual(
            select.classify(boe(8, "2A", "Real Decreto 1078/2026, por el que se dispone el cese")),
            "politica",
        )
        self.assertIsNone(select.classify(boe(9, "2A", "Resolución de 16 de noviembre")))
        self.assertIsNone(select.classify(boe(10, "1", "Leyenda de la Resolución")))

    def test_boe_administracion(self):
        self.assertEqual(
            select.classify(boe(11, "1", "Real Decreto 1034/2026, por el que se regula")),
            "administracion",
        )
        self.assertEqual(select.classify(boe(12, "1", "Orden HAC/1/2026, de 2 de enero")), "administracion")
        self.assertIsNone(select.classify(boe(13, "1", "Resolución de 17 de noviembre")))
        self.assertIsNone(select.classify(boe(14, "3", "Orden de 3 de noviembre")))

    def test_bdns_convocatoria(self):
        self.assertEqual(select.classify(conv(1, 500000)), "subvenciones")
        self.assertIsNone(select.classify(conv(2, 499999)))
        self.assertIsNone(select.classify(conv(3, None)))
        self.assertIsNone(select.classify(conv(4, 2600000, nivel1="OTROS", ambito=None)))

    def test_bdns_concesion(self):
        self.assertEqual(select.classify(conc("A", 1011650, nif="Q3318001I")), "subvenciones")
        self.assertIsNone(select.classify(conc("B", 99999)))
        # Natural person (masked NIF or DNI): never a candidate (D20).
        self.assertIsNone(select.classify(conc("C", 500000, nif="***8880**")))
        self.assertIsNone(select.classify(conc("D", 500000, nif="12345678Z")))
        self.assertIsNone(select.classify(conc("E", 500000, nivel1="OTROS", ambito=None)))


class ChooseTest(unittest.TestCase):
    def test_excludes_keys_with_article(self):
        rec = placsp(1, 200000)
        chosen = select.choose([rec], [article(rec, "contratos")], CONFIG, NOW)
        self.assertEqual(chosen, [])

    def test_sets_tema(self):
        chosen = select.choose([placsp(1, 200000)], published_everywhere(), CONFIG, NOW)
        self.assertEqual([r["tema"] for r in chosen], ["contratos"])

    def test_empty_sections_first(self):
        # Many big PLACSP contracts and one BOE sentence: with no published article
        # in tribunales, the sentence is chosen first although it has no amount.
        records = [placsp(i, 1000000 + i) for i in range(10)] + [
            boe(1, "T", "Sentencia 1/2026")
        ]
        articles = [a for a in published_everywhere() if a["tema"] != "tribunales"]
        chosen = select.choose(records, articles, {"ai": {"max_articles_per_day": 2}}, NOW)
        self.assertEqual(chosen[0]["key"], "boe:BOE-A-2026-1")
        self.assertEqual(len(chosen), 2)

    def test_quotas(self):
        records = (
            [placsp(i, 200000 + i) for i in range(8)]
            + [boe(100 + i, "1", f"Orden {i}") for i in range(8)]
            + [conv(i, 600000 + i) for i in range(8)]
        )
        chosen = select.choose(records, published_everywhere(), CONFIG, NOW)
        sources = [r["source"] for r in chosen]
        self.assertEqual(len(chosen), 12)
        self.assertEqual(sources.count("placsp"), 5)
        self.assertEqual(sources.count("boe"), 4)
        self.assertEqual(sources.count("bdns"), 3)

    def test_unused_quota_goes_to_other_sources(self):
        records = [placsp(i, 200000 + i) for i in range(10)] + [boe(1, "1", "Orden 1")]
        chosen = select.choose(records, published_everywhere(), CONFIG, NOW)
        sources = [r["source"] for r in chosen]
        self.assertEqual(sources.count("boe"), 1)
        self.assertEqual(sources.count("placsp"), 10)

    def test_amount_order_alternating_ambitos(self):
        records = [
            placsp(1, 900000, ambito="local"),
            placsp(2, 800000, ambito="local"),
            placsp(3, 300000, ambito="nacional"),
            placsp(4, 1000000, ambito="local"),
        ]
        chosen = select.choose(records, published_everywhere(), CONFIG, NOW)
        self.assertEqual(
            [r["key"] for r in chosen], ["placsp:4", "placsp:3", "placsp:1", "placsp:2"]
        )

    def test_boe_keeps_summary_order(self):
        records = [boe(3, "1", "Orden 3"), boe(1, "1", "Orden 1"), boe(2, "1", "Orden 2")]
        chosen = select.choose(records, published_everywhere(), CONFIG, NOW)
        self.assertEqual(
            [r["key"] for r in chosen],
            ["boe:BOE-A-2026-3", "boe:BOE-A-2026-1", "boe:BOE-A-2026-2"],
        )

    def test_daily_cap_counts_articles_created_today(self):
        today = [
            article(placsp(900 + i, 200000), "contratos", "pending", "2026-11-30T08:00:00+01:00")
            for i in range(10)
        ]
        yesterday = [
            article(placsp(950 + i, 200000), "contratos", "pending", "2026-11-29T08:00:00+01:00")
            for i in range(5)
        ]
        records = [placsp(i, 200000 + i) for i in range(10)]
        chosen = select.choose(records, published_everywhere() + today + yesterday, CONFIG, NOW)
        self.assertEqual(len(chosen), 2)
        full = [
            article(placsp(800 + i, 200000), "contratos", "pending", "2026-11-30T07:00:00+01:00")
            for i in range(12)
        ]
        self.assertEqual(select.choose(records, published_everywhere() + full, CONFIG, NOW), [])

    def test_deterministic(self):
        records = (
            [placsp(i, 200000 + (i % 3), ambito=["local", "nacional"][i % 2]) for i in range(9)]
            + [boe(i, "1", f"Orden {i}") for i in range(6)]
            + [conv(i, 600000) for i in range(5)]
        )
        first = select.choose(records, [], CONFIG, NOW)
        for _ in range(3):
            self.assertEqual(select.choose(records, [], CONFIG, NOW), first)


class UpdatesTest(unittest.TestCase):
    def setUp(self):
        self.original = placsp(1, 200000, adjudicatario="EMPRESA SL", nif="B11111111")
        self.article = article(self.original, "contratos")

    def _updates(self, rec):
        return select.updates([rec], [self.article])

    def test_new_winner(self):
        rec = placsp(1, 200000, adjudicatario="OTRA SA", nif="A22222222")
        self.assertEqual(self._updates(rec), [(self.article, rec)])

    def test_new_amount(self):
        rec = placsp(1, 250000, adjudicatario="EMPRESA SL", nif="B11111111")
        self.assertEqual(len(self._updates(rec)), 1)

    def test_anul(self):
        rec = placsp(1, 200000, estado="ANUL", adjudicatario="EMPRESA SL", nif="B11111111")
        self.assertEqual(self._updates(rec), [(self.article, rec)])

    def test_other_change_gives_nothing(self):
        rec = placsp(1, 200000, estado="ADJ", adjudicatario="EMPRESA SL", nif="B11111111")
        rec["facts"]["fecha_actualizacion"] = "2026-11-30T10:00:00+01:00"
        rec["facts"]["objeto"] = "Otro objeto"
        self.assertEqual(self._updates(rec), [])
        self.assertEqual(self._updates(self.original), [])

    def test_apply_update_keeps_slug_and_dates(self):
        self.article["date_published"] = "2026-11-02T09:00:00+01:00"
        rec = placsp(1, 200000, estado="ANUL", adjudicatario="EMPRESA SL", nif="B11111111")
        with tempfile.TemporaryDirectory() as tmp:
            store.save_article(tmp, self.article)
            new, updated = select.apply(tmp, [], self._updates(rec), NOW)
            self.assertEqual(new, [])
            [saved] = store.load_articles(tmp)
        self.assertEqual(updated, [saved])
        self.assertEqual(saved["status"], "pending")
        self.assertEqual(saved["facts"]["estado"], "ANUL")
        for name in ("slug", "created_at", "date_published"):
            self.assertEqual(saved[name], self.article[name])
        self.assertEqual(saved["fingerprint"], store.fingerprint(saved["facts"], saved["text"]))
        # The updated facts are the new baseline: the same record gives no update.
        self.assertEqual(select.updates([rec], [saved]), [])


def ingest_args(content):
    return argparse.Namespace(
        config=str(SITE_TOML), content=str(content), date=None, from_files=str(RAW)
    )


class DoubleIngestTest(unittest.TestCase):
    def test_second_ingest_changes_nothing(self):
        from lamirada import ingest

        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(ingest.main(ingest_args(tmp)), 0)
                first = dedup.snapshot(tmp)
                self.assertEqual(ingest.main(ingest_args(tmp)), 0)
                second = dedup.snapshot(tmp)
            articles = store.load_articles(tmp)
        self.assertGreater(len(first), 0)
        self.assertEqual(first, second)
        self.assertIn("ingest: 0 new, 0 updated", out.getvalue())
        self.assertEqual(
            sorted(a["key"] for a in articles),
            sorted(
                [
                    "bdns:conc:SB160233736",
                    "bdns:conv:945387",
                    "boe:BOE-A-2026-24700",
                    "boe:BOE-A-2026-24791",
                    "boe:BOE-A-2026-24811",
                    "boe:BOE-A-2026-24906",
                    "boe:BOE-A-2026-24922",
                    "placsp:21026807",
                    "placsp:21026829",
                    "placsp:21026841",
                ]
            ),
        )
        self.assertTrue(all(a["status"] == "pending" for a in articles))
        sentencia = next(a for a in articles if a["key"] == "boe:BOE-A-2026-24791")
        self.assertEqual(sentencia["tema"], "tribunales")
        self.assertTrue(sentencia["text"])

    def test_verify_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(config=str(SITE_TOML), content=str(Path(tmp) / "none"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = dedup.main(args)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("OK", out.getvalue())


if __name__ == "__main__":
    unittest.main()
