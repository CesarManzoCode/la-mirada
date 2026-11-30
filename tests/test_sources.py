import argparse
import contextlib
import datetime
import io
import json
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from lamirada import sources
from lamirada.sources import bdns, boe, net, placsp
from lamirada.verify import ingest as verify_ingest

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "tests" / "fixtures" / "raw"
SITE_TOML = ROOT / "config" / "site.toml"
FEED = RAW / "placsp" / "licitacionesPerfilesContratanteCompleto3.atom"

CONFIG = {
    "site": {"base_url": "https://la-mirada.pages.dev"},
    "sources": {
        "placsp_max_pages": 3,
        "bdns_max_pages": 20,
        "bdns_max_detail": 60,
        "timeout_seconds": 300,
    },
}

# Real body of the API for a day without BOE (29 nov 2026, HTTP 404).
SUMARIO_404_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<response>
  <status>
    <code>404</code>
    <text>La informaci\xc3\xb3n solicitada no existe</text>
  </status>
  <data/>
</response>
"""


def by_key(records):
    return {r["key"]: r for r in records}


def sumario_items(day):
    return boe.parse_sumario((RAW / "boe" / f"sumario-{day}.json").read_bytes())


class BoeSumarioTest(unittest.TestCase):
    def test_sumario_25_mixes_objects_and_lists(self):
        items = sumario_items("20261125")
        self.assertEqual(
            [i["identificador"] for i in items],
            ["BOE-A-2026-24700", "BOE-A-2026-24704", "BOE-A-2026-24791", "BOE-A-2026-24795"],
        )
        rdl = items[0]
        self.assertEqual(rdl["seccion"], "1")
        self.assertEqual(rdl["departamento"], "JEFATURA DEL ESTADO")
        self.assertEqual(rdl["epigrafe"], "Medidas urgentes")
        self.assertTrue(rdl["titulo"].startswith("Real Decreto-ley 42/2026"))
        self.assertEqual(rdl["url_html"], "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-24700")
        self.assertEqual(rdl["url_xml"], "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2026-24700")
        self.assertEqual(rdl["fecha"], "2026-11-25")
        sentencia = items[2]
        self.assertEqual(sentencia["seccion"], "T")
        self.assertEqual(sentencia["epigrafe"], "Sentencias")
        self.assertIn("Sentencia 68/2026", sentencia["titulo"])
        self.assertEqual(items[3]["epigrafe"], "Autos")

    def test_sumario_26_and_27(self):
        self.assertEqual(
            [(i["identificador"], i["seccion"]) for i in sumario_items("20261126")],
            [("BOE-A-2026-24811", "2A")],
        )
        items = sumario_items("20261127")
        self.assertEqual(
            [i["identificador"] for i in items],
            ["BOE-A-2026-24906", "BOE-A-2026-24922", "BOE-A-2026-24930", "BOE-A-2026-25009"],
        )
        self.assertEqual(items[3]["seccion"], "3")
        self.assertEqual(items[3]["departamento"], "COMUNIDAD AUTÓNOMA DE GALICIA")

    def _sumario(self, seccion):
        return json.dumps(
            {
                "status": {"code": "200", "text": "ok"},
                "data": {
                    "sumario": {
                        "metadatos": {"publicacion": "BOE", "fecha_publicacion": "20261104"},
                        "diario": {"numero": "280", "seccion": seccion},
                    }
                },
            }
        )

    def _item(self, n):
        return {
            "identificador": f"BOE-A-2026-{n}",
            "titulo": f"Orden {n}",
            "url_html": {"texto": f"https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-{n}"},
        }

    def test_sections_and_departments_as_object(self):
        data = self._sumario(
            {
                "codigo": "1",
                "nombre": "I. Disposiciones generales",
                "departamento": {
                    "nombre": "MINISTERIO DE HACIENDA",
                    "epigrafe": {"nombre": "Impuestos", "item": self._item(1)},
                },
            }
        )
        items = boe.parse_sumario(data)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["identificador"], "BOE-A-2026-1")
        self.assertEqual(items[0]["departamento"], "MINISTERIO DE HACIENDA")
        self.assertEqual(items[0]["epigrafe"], "Impuestos")
        self.assertEqual(items[0]["url_html"], "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1")
        self.assertEqual(items[0]["fecha"], "2026-11-04")

    def test_sections_and_departments_as_lists_and_direct_items(self):
        data = self._sumario(
            [
                {
                    "codigo": "1",
                    "departamento": [
                        {"nombre": "A", "item": [self._item(1), self._item(2)]},
                        {"nombre": "B", "texto": {"epigrafe": [{"nombre": "E", "item": [self._item(3)]}]}},
                    ],
                },
                {"codigo": "3", "departamento": [{"nombre": "C", "item": self._item(4)}]},
            ]
        )
        items = boe.parse_sumario(data)
        self.assertEqual(
            [(i["identificador"][-1], i["seccion"], i["departamento"], i["epigrafe"]) for i in items],
            [("1", "1", "A", ""), ("2", "1", "A", ""), ("3", "1", "B", "E"), ("4", "3", "C", "")],
        )

    def test_sumario_404_is_empty(self):
        self.assertEqual(boe.parse_sumario(b'{"status": {"code": "404", "text": "x"}}'), [])
        self.assertEqual(boe.parse_sumario(SUMARIO_404_XML), [])

    def test_fetch_sumario_http_404_is_empty(self):
        error = urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(SUMARIO_404_XML))
        with mock.patch("lamirada.sources.net.fetch", side_effect=error):
            self.assertEqual(boe.fetch_sumario(CONFIG, datetime.date(2026, 11, 29)), [])

    def test_ambito_by_department(self):
        self.assertEqual(boe.ambito("COMUNIDAD AUTÓNOMA DE GALICIA"), "autonomico")
        self.assertEqual(boe.ambito("ADMINISTRACIÓN LOCAL"), "local")
        self.assertEqual(boe.ambito("TRIBUNAL CONSTITUCIONAL"), "nacional")


class BoeRecordTest(unittest.TestCase):
    def test_to_record(self):
        record = boe.to_record(sumario_items("20261125")[2])
        self.assertEqual(record["key"], "boe:BOE-A-2026-24791")
        self.assertEqual(record["source"], "boe")
        self.assertEqual(record["organismo"], "TRIBUNAL CONSTITUCIONAL")
        self.assertEqual(record["fecha"], "2026-11-25")
        self.assertEqual(record["ambito"], "nacional")
        self.assertIsNone(record["tema"])
        self.assertEqual(record["source_url"], "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-24791")
        self.assertEqual(record["source_urls"], [record["source_url"]])
        self.assertEqual(record["text"], "")
        facts = record["facts"]
        self.assertEqual(facts["identificador"], "BOE-A-2026-24791")
        self.assertEqual(facts["seccion"], "T")
        self.assertEqual(facts["departamento"], "TRIBUNAL CONSTITUCIONAL")
        self.assertEqual(facts["epigrafe"], "Sentencias")
        self.assertEqual(facts["fecha_publicacion"], "2026-11-25")
        self.assertEqual(facts["titulo"], record["title"])

    def test_autonomic_record(self):
        record = boe.to_record(sumario_items("20261127")[3])
        self.assertEqual(record["key"], "boe:BOE-A-2026-25009")
        self.assertEqual(record["ambito"], "autonomico")

    def test_documento_and_enrich(self):
        doc = boe.parse_documento((RAW / "boe" / "docs" / "BOE-A-2026-24922.xml").read_bytes())
        self.assertEqual(doc["facts"]["rango"], "Real Decreto")
        self.assertEqual(doc["facts"]["fecha_disposicion"], "2026-11-26")
        self.assertEqual(doc["facts"]["diario_numero"], 295)
        self.assertEqual(doc["facts"]["numero_oficial"], "1053/2026")
        self.assertIn("Subvenciones", doc["facts"]["materias"])
        self.assertTrue(doc["text"].startswith("La Ley 38/2003, de 17 de noviembre, General de Subvenciones"))
        self.assertNotIn("<", doc["text"])
        self.assertLessEqual(len(doc["text"]), boe.TEXT_LIMIT)

        record = boe.to_record(sumario_items("20261127")[1])
        enriched = boe.enrich(record, doc)
        self.assertEqual(enriched["key"], "boe:BOE-A-2026-24922")
        self.assertEqual(enriched["facts"]["rango"], "Real Decreto")
        self.assertEqual(enriched["facts"]["identificador"], "BOE-A-2026-24922")
        self.assertEqual(enriched["text"], doc["text"])
        self.assertEqual(record["text"], "")
        self.assertNotIn("rango", record["facts"])

    def test_long_body_is_truncated(self):
        doc = boe.parse_documento((RAW / "boe" / "docs" / "BOE-A-2026-24791.xml").read_bytes())
        self.assertEqual(len(doc["text"]), boe.TEXT_LIMIT)

    def test_every_fixture_document_parses(self):
        for path in sorted((RAW / "boe" / "docs").glob("*.xml")):
            doc = boe.parse_documento(path.read_bytes())
            self.assertTrue(doc["text"], path.name)
            self.assertIn("rango", doc["facts"], path.name)

    def test_fetch_documento_from_files(self):
        data = boe.fetch_documento(CONFIG, "BOE-A-2026-24811", from_files=RAW)
        self.assertIn(b"BOE-A-2026-24811", data)


class PlacspTest(unittest.TestCase):
    def setUp(self):
        self.records, self.next_url = placsp.parse_feed(FEED.read_bytes())
        self.by_key = by_key(self.records)

    def test_entries_and_next_url(self):
        self.assertEqual(
            [r["key"] for r in self.records],
            [
                "placsp:21026829",
                "placsp:21026807",
                "placsp:21026841",
                "placsp:21026788",
                "placsp:21026808",
                "placsp:20671100",
                "placsp:20886798",
            ],
        )
        self.assertEqual(
            self.next_url,
            "https://contrataciondelestado.es/sindicacion/sindicacion_643/"
            "licitacionesPerfilesContratanteCompleto3_20261130_201526.atom",
        )

    def test_parse_feed_accepts_a_file(self):
        with FEED.open("rb") as f:
            records, next_url = placsp.parse_feed(f)
        self.assertEqual(len(records), 7)
        self.assertEqual(next_url, self.next_url)

    def test_autonomic_award(self):
        r = self.by_key["placsp:21026807"]
        self.assertEqual(r["source"], "placsp")
        self.assertEqual(
            r["source_url"],
            "https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion"
            "&idEvl=hSgBF6LclCktm4eBPtV6eQ%3D%3D",
        )
        self.assertEqual(
            r["organismo"],
            "Consejería de Infraestructuras y Desarrollo Territorial de la Región de Murcia",
        )
        self.assertEqual(r["ambito"], "autonomico")
        self.assertIsNone(r["tema"])
        self.assertEqual(r["fecha"], "2026-10-19")
        f = r["facts"]
        self.assertEqual(f["expediente"], "14032/2026")
        self.assertEqual(f["estado"], "ADJ")
        self.assertEqual(f["tipo_contrato"], "Obras")
        self.assertEqual(f["organismo_nif"], "S3011001I")
        self.assertEqual(f["lugar"], "Murcia")
        self.assertEqual(f["procedimiento_codigo"], "3")
        self.assertEqual(f["presupuesto_sin_iva"], 854144.15)
        self.assertEqual(f["presupuesto_sin_iva_texto"], "854.144,15 euros")
        self.assertEqual(f["fecha_adjudicacion"], "2026-10-19")
        self.assertEqual(f["ofertas_recibidas"], 1)
        self.assertEqual(f["adjudicatario"], "PAVIMENTOS ASFALTICOS LARIO, S.L.")
        self.assertEqual(f["adjudicatario_nif"], "B30115372")
        self.assertEqual(f["importe_adjudicado_sin_iva"], 854144.15)
        self.assertEqual(f["importe_adjudicado_sin_iva_texto"], "854.144,15 euros")
        self.assertEqual(f["importe_adjudicado_con_iva"], 1033514.42)
        self.assertEqual(f["importe_adjudicado_con_iva_texto"], "1.033.514,42 euros")
        self.assertEqual(f["fecha_actualizacion"], "2026-11-30T18:04:23.159+01:00")

    def test_state_and_local_awards(self):
        estatal = self.by_key["placsp:21026829"]
        self.assertEqual(estatal["ambito"], "nacional")
        self.assertEqual(estatal["fecha"], "2026-11-24")
        self.assertEqual(estatal["facts"]["estado"], "RES")
        self.assertEqual(estatal["facts"]["presupuesto_sin_iva"], 1982880)
        self.assertEqual(estatal["facts"]["presupuesto_sin_iva_texto"], "1.982.880 euros")
        self.assertEqual(estatal["facts"]["importe_adjudicado_sin_iva_texto"], "1.845.334,67 euros")
        self.assertEqual(estatal["facts"]["ofertas_recibidas"], 7)
        self.assertEqual(estatal["facts"]["adjudicatario_nif"], "A78053147")
        local = self.by_key["placsp:21026841"]
        self.assertEqual(local["ambito"], "local")
        self.assertEqual(local["fecha"], "2026-11-27")
        self.assertEqual(local["facts"]["organismo_nif"], "P2807900B")
        self.assertEqual(local["facts"]["adjudicatario"], "EIFFAGE ENERGÍA, S.L.U.")
        self.assertEqual(local["facts"]["importe_adjudicado_sin_iva"], 329272.46)
        self.assertEqual(local["facts"]["importe_adjudicado_con_iva_texto"], "398.419,67 euros")

    def test_open_tender_has_no_award(self):
        r = self.by_key["placsp:21026808"]
        self.assertEqual(r["facts"]["estado"], "PUB")
        self.assertNotIn("adjudicatario", r["facts"])
        self.assertNotIn("importe_adjudicado_sin_iva", r["facts"])
        self.assertEqual(r["facts"]["presupuesto_sin_iva_texto"], "62.523,98 euros")
        self.assertEqual(r["fecha"], "2026-11-30")

    def test_resolved_without_winner_uses_updated(self):
        r = self.by_key["placsp:20886798"]
        self.assertEqual(r["facts"]["estado"], "RES")
        self.assertNotIn("adjudicatario", r["facts"])
        self.assertEqual(r["fecha"], "2026-11-30")

    def test_party_type_5_has_no_ambito(self):
        r = self.by_key["placsp:20671100"]
        self.assertEqual(r["facts"]["tipo_poder_adjudicador_codigo"], "5")
        self.assertIsNone(r["ambito"])


class BdnsTest(unittest.TestCase):
    def setUp(self):
        data = (RAW / "bdns" / "concesiones-20261127.json").read_bytes()
        self.concesiones, self.last = bdns.parse_concesiones(data)
        self.by_key = by_key(self.concesiones)

    def test_concesiones_page(self):
        self.assertTrue(self.last)
        self.assertEqual(len(self.concesiones), 5)

    def test_legal_person_above_threshold(self):
        r = self.by_key["bdns:conc:SB160233736"]
        self.assertEqual(r["source"], "bdns")
        self.assertEqual(r["organismo"], "CONSEJERÍA DE CIENCIA, EMPRESAS, FORMACIÓN Y EMPLEO")
        self.assertEqual(r["fecha"], "2026-11-27")
        self.assertEqual(r["ambito"], "autonomico")
        self.assertIsNone(r["tema"])
        self.assertEqual(
            r["source_url"], "https://www.infosubvenciones.es/bdnstrans/GE/es/convocatorias/944528"
        )
        f = r["facts"]
        self.assertTrue(f["beneficiario_persona_juridica"])
        self.assertEqual(f["beneficiario"], "UNIVERSIDAD DE OVIEDO")
        self.assertEqual(f["beneficiario_nif"], "Q3318001I")
        self.assertEqual(f["importe"], 1011650)
        self.assertEqual(f["importe_texto"], "1.011.650 euros")

    def test_legal_person_below_threshold_local(self):
        r = self.by_key["bdns:conc:SB160231346"]
        self.assertEqual(r["ambito"], "local")
        self.assertTrue(r["facts"]["beneficiario_persona_juridica"])
        self.assertEqual(r["facts"]["importe_texto"], "40.000 euros")

    def test_natural_person_is_detected_and_not_named(self):
        r = self.by_key["bdns:conc:SB160233730"]
        self.assertFalse(r["facts"]["beneficiario_persona_juridica"])
        self.assertNotIn("beneficiario", r["facts"])
        self.assertNotIn("beneficiario_nif", r["facts"])
        self.assertNotIn("FERNANDO", json.dumps(r, ensure_ascii=False))

    def test_split_and_legal_person_rule(self):
        self.assertEqual(
            bdns.split_beneficiario("B36691236 LEOMOTOR ASTURIAS SL"), ("B36691236", "LEOMOTOR ASTURIAS SL")
        )
        self.assertTrue(bdns.is_persona_juridica("E21908827"))
        self.assertFalse(bdns.is_persona_juridica("***8880**"))
        self.assertFalse(bdns.is_persona_juridica("12345678Z"))

    def test_convocatorias_with_detail(self):
        items, last = bdns.parse_convocatorias(
            (RAW / "bdns" / "convocatorias-20261127.json").read_bytes()
        )
        self.assertTrue(last)
        self.assertEqual(len(items), 3)
        records = {}
        for item in items:
            n = item["numeroConvocatoria"]
            detalle = bdns.parse_detalle((RAW / "bdns" / f"convocatoria-{n}.json").read_bytes())
            records[n] = bdns.convocatoria_record(item, detalle)
        madrid = records["945387"]
        self.assertEqual(madrid["key"], "bdns:conv:945387")
        self.assertEqual(madrid["ambito"], "autonomico")
        self.assertEqual(madrid["fecha"], "2026-11-27")
        self.assertEqual(madrid["organismo"], "CONSEJERÍA DE FAMILIA, JUVENTUD Y ASUNTOS SOCIALES")
        self.assertEqual(madrid["facts"]["presupuesto_total"], 1000000)
        self.assertEqual(madrid["facts"]["presupuesto_total_texto"], "1.000.000 euros")
        self.assertEqual(madrid["facts"]["tipo_convocatoria"], "Concesión directa - instrumental")
        self.assertEqual(
            madrid["source_url"], "https://www.infosubvenciones.es/bdnstrans/GE/es/convocatorias/945387"
        )
        self.assertEqual(records["945374"]["ambito"], "nacional")
        self.assertEqual(records["945374"]["facts"]["presupuesto_total_texto"], "266.436 euros")
        self.assertEqual(records["945374"]["facts"]["fecha_fin_solicitud"], "2026-12-31")
        otros = records["945403"]
        self.assertIsNone(otros["ambito"])
        self.assertEqual(otros["organismo"], "UNIVERSIDAD DE MURCIA")

    def test_convocatoria_without_detail(self):
        r = bdns.convocatoria_record({"numeroConvocatoria": "1", "nivel1": "LOCAL", "fechaRecepcion": "2026-11-27"})
        self.assertEqual(r["key"], "bdns:conv:1")
        self.assertNotIn("presupuesto_total", r["facts"])


class CollectTest(unittest.TestCase):
    def test_from_files_reads_the_whole_tree_without_network(self):
        with mock.patch("lamirada.sources.net.fetch", side_effect=AssertionError("network")):
            records, watermark = sources.collect(
                CONFIG, datetime.date(2026, 11, 30), from_files=RAW, watermark="2026-11-30T00:00:00+01:00"
            )
        self.assertEqual(watermark, "2026-11-30T00:00:00+01:00")
        keys = [r["key"] for r in records]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 9 + 7 + 5 + 3)
        counts = {s: sum(1 for r in records if r["source"] == s) for s in ("boe", "placsp", "bdns")}
        self.assertEqual(counts, {"boe": 9, "placsp": 7, "bdns": 8})
        self.assertIn("boe:BOE-A-2026-24811", keys)
        self.assertIn("placsp:21026807", keys)
        self.assertIn("bdns:conc:SB160233736", keys)
        conv = by_key(records)["bdns:conv:945387"]
        self.assertEqual(conv["facts"]["presupuesto_total"], 1000000)
        for r in records:
            self.assertEqual(
                set(r),
                {"key", "source", "source_url", "source_urls", "organismo", "fecha",
                 "ambito", "tema", "title", "facts", "text"},
            )
            datetime.date.fromisoformat(r["fecha"])

    def test_placsp_watermark_stops_and_advances(self):
        feed = FEED.read_bytes()
        empty = b'{"content": [], "last": true}'

        def fake_fetch(url, accept=None, timeout=None, base_url=None):
            if "contrataciondelestado" in url:
                return feed
            if "boe.es" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return empty

        with mock.patch("lamirada.sources.net.fetch", side_effect=fake_fetch) as fetch:
            records, watermark = sources.collect(
                CONFIG, datetime.date(2026, 11, 29), watermark="2026-11-30T18:00:00+01:00"
            )
        keys = [r["key"] for r in records]
        # Newer than 18:00: 21026807 (18:04), 21026788 (20:07), 21026808 (18:03), 20886798 (18:19).
        self.assertEqual(
            keys, ["placsp:21026807", "placsp:21026788", "placsp:21026808", "placsp:20886798"]
        )
        self.assertEqual(watermark, "2026-11-30T20:07:41.554+01:00")
        placsp_calls = [c for c in fetch.call_args_list if "contrataciondelestado" in c.args[0]]
        self.assertEqual(len(placsp_calls), 1)

    def test_bootstrap_reads_seven_boe_days(self):
        def fake_fetch(url, accept=None, timeout=None, base_url=None):
            if "boe.es" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            if "contrataciondelestado" in url:
                return b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
            return b'{"content": [], "last": true}'

        with mock.patch("lamirada.sources.net.fetch", side_effect=fake_fetch) as fetch:
            records, _ = sources.collect(CONFIG, datetime.date(2026, 11, 27), bootstrap=True)
        self.assertEqual(records, [])
        boe_urls = [c.args[0] for c in fetch.call_args_list if "boe.es" in c.args[0]]
        self.assertEqual(len(boe_urls), 7)
        self.assertTrue(boe_urls[0].endswith("20261121"))
        self.assertTrue(boe_urls[-1].endswith("20261127"))
        bdns_urls = [c.args[0] for c in fetch.call_args_list if "infosubvenciones" in c.args[0]]
        self.assertTrue(all("fechaDesde=21/11/2026" in u for u in bdns_urls))

    def test_no_network_propagates(self):
        with mock.patch("lamirada.sources.net.fetch", side_effect=net.NetworkUnavailable("dns")):
            with self.assertRaises(net.NetworkUnavailable):
                sources.collect(CONFIG, datetime.date(2026, 11, 27))


class NetTest(unittest.TestCase):
    def test_user_agent(self):
        from lamirada import __version__

        self.assertEqual(
            net.user_agent("https://la-mirada.pages.dev"),
            f"la-mirada/{__version__} (+https://la-mirada.pages.dev/contacto/)",
        )

    def test_url_error_is_network_unavailable(self):
        error = urllib.error.URLError(OSError("Name or service not known"))
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(net.NetworkUnavailable):
                net.fetch("https://boe.es/x")

    def test_http_error_propagates(self):
        error = urllib.error.HTTPError("https://boe.es/x", 500, "Error", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(urllib.error.HTTPError):
                net.fetch("https://boe.es/x")


class VerifyIngestTest(unittest.TestCase):
    def _args(self):
        return argparse.Namespace(config=str(SITE_TOML))

    def test_no_network_returns_77(self):
        out = io.StringIO()
        with mock.patch("lamirada.sources.net.fetch", side_effect=net.NetworkUnavailable("dns")):
            with contextlib.redirect_stdout(out):
                code = verify_ingest.main(self._args())
        self.assertEqual(code, 77)
        self.assertIn("no network", out.getvalue())

    def test_ok_with_fixture_responses(self):
        sumario = (RAW / "boe" / "sumario-20261127.json").read_bytes()
        feed = FEED.read_bytes()
        conc = (RAW / "bdns" / "concesiones-20261127.json").read_bytes()

        def fake_fetch(url, accept=None, timeout=None, base_url=None):
            if "boe.es" in url:
                self.assertTrue(url.endswith("/20261127"))
                return sumario
            if "contrataciondelestado" in url:
                return feed
            self.assertIn("fechaDesde=27/11/2026", url)
            return conc

        out = io.StringIO()
        with mock.patch("lamirada.sources.net.fetch", side_effect=fake_fetch):
            with contextlib.redirect_stdout(out):
                code = verify_ingest.main(self._args())
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("boe: 4 records", out.getvalue())
        self.assertIn("placsp: 7 records", out.getvalue())
        self.assertIn("bdns: 5 records", out.getvalue())
        self.assertTrue(out.getvalue().rstrip().endswith("OK"))

    def test_http_error_is_a_failure(self):
        def fake_fetch(url, accept=None, timeout=None, base_url=None):
            raise urllib.error.HTTPError(url, 503, "Unavailable", {}, None)

        out = io.StringIO()
        with mock.patch("lamirada.sources.net.fetch", side_effect=fake_fetch):
            with contextlib.redirect_stdout(out):
                code = verify_ingest.main(self._args())
        self.assertEqual(code, 1)
        self.assertIn("placsp: HTTPError", out.getvalue())


if __name__ == "__main__":
    unittest.main()
