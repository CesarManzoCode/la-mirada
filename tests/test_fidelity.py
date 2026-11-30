import argparse
import contextlib
import io
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from lamirada import fidelity, store, taxonomy
from lamirada.verify import fidelity as verify_fidelity

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "tests" / "fixtures" / "content"


def article(facts=None, text="", headline="", subheadline="", body=()):
    return {
        "key": "placsp:1",
        "slug": "prueba-000000",
        "status": "published",
        "source_url": "https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion&idEvl=x",
        "facts": dict(facts or {}),
        "text": text,
        "headline": headline,
        "subheadline": subheadline,
        "body": list(body),
    }


FACTS = {
    "adjudicatario": "J.CAMPOAMOR,S.A.",
    "organismo": "Ayuntamiento de Móstoles",
    "fecha_adjudicacion": "2026-11-18",
    "importe_adjudicado_sin_iva": 1234567.89,
    "importe_adjudicado_sin_iva_texto": "1.234.567,89 euros",
    "ofertas_recibidas": 4,
    "expediente": "68/2026",
}

FAITHFUL = article(
    FACTS,
    headline="El Ayuntamiento de Móstoles adjudica un contrato por 1.234.567,89 euros",
    subheadline="J. Campoamor, S.A. ganó el expediente 68/2026 entre 4 ofertas.",
    body=[
        "El Ayuntamiento de Móstoles adjudicó el 18 de noviembre de 2026 el contrato a J. Campoamor, S.A. por 1.234.567,89 euros.",
        "Al procedimiento, con el expediente 68/2026, se presentaron 4 ofertas en 2026.",
    ],
)


def names(text):
    return [value for kind, value in fidelity.extract(text) if kind == "name"]


def numbers(text):
    return [value for kind, value in fidelity.extract(text) if kind == "number"]


class NumberTest(unittest.TestCase):
    def test_spanish_and_dot_decimal_formats_are_the_same_number(self):
        self.assertEqual(numbers("1.234.567,89 euros"), [Decimal("1234567.89")])
        self.assertEqual(numbers("1234567.89 euros"), [Decimal("1234567.89")])

    def test_thousands_dots_and_plain_integers(self):
        self.assertEqual(numbers("1.000.000 euros y 329.272 euros"), [1000000, 329272])
        self.assertEqual(numbers("el artículo 48"), [48])

    def test_slash_number_is_two_numbers(self):
        self.assertEqual(numbers("Sentencia 68/2026"), [68, 2026])

    def test_millones_and_mil_count_as_whole_numbers(self):
        self.assertEqual(numbers("1,2 millones de euros"), [Decimal("1200000")])
        self.assertEqual(numbers("3 mil personas"), [3000])
        self.assertEqual(numbers("1.500 millones"), [1500000000])
        self.assertEqual(numbers("2 mil millones"), [2000000000])

    def test_sentence_final_dot_is_not_part_of_the_number(self):
        self.assertEqual(numbers("Se aprobó en 2026. Después"), [2026])

    def test_decimal_with_single_dot(self):
        self.assertEqual(numbers("el artículo 22.2"), [Decimal("22.2")])


class DateTest(unittest.TestCase):
    def test_written_date_to_iso_without_numbers(self):
        self.assertEqual(fidelity.extract("el 27 de noviembre de 2026"), [("date", "2026-11-27")])

    def test_slash_date_to_iso(self):
        self.assertEqual(fidelity.extract("el 27/11/2026"), [("date", "2026-11-27")])

    def test_date_without_year_gives_the_day_as_number(self):
        self.assertEqual(fidelity.extract("de 24 de noviembre"), [("number", 24)])

    def test_corpus_dates_in_every_format(self):
        corpus = article(
            {"a": "2026-11-18", "b": "20261119", "c": "20/11/2026", "d": "2026-11-21T10:00:00+01:00"},
            text="aprobado el 22 de noviembre de 2026",
        )
        _, _, dates = fidelity.build_corpus(corpus)
        self.assertLessEqual(
            {"2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22"}, dates
        )


class NameTest(unittest.TestCase):
    def test_sequence_with_connectors(self):
        self.assertEqual(
            names("lo adjudica el Ministerio de Hacienda y Función Pública hoy"),
            ["Ministerio de Hacienda y Función Pública"],
        )

    def test_trailing_and_leading_connectors_are_dropped(self):
        self.assertEqual(names("según la Junta de Andalucía y la empresa"), ["Junta de Andalucía"])

    def test_single_sentence_initial_word_is_not_a_name(self):
        self.assertEqual(names("Adjudicado el contrato. Después se firmó."), [])

    def test_sentence_initial_word_in_a_sequence_is_a_name(self):
        self.assertEqual(names("Telefónica Soluciones gana el contrato"), ["Telefónica Soluciones"])

    def test_sentence_initial_word_before_connector_is_dropped(self):
        self.assertEqual(names("Según la Diputación de Sevilla, el plazo"), ["Diputación de Sevilla"])

    def test_capitalised_word_inside_a_sentence_is_a_name(self):
        self.assertEqual(names("la obra está en Murcia"), ["Murcia"])

    def test_upper_case_words_are_names(self):
        self.assertEqual(names("lo concede la CONSEJERÍA DE SANIDAD"), ["CONSEJERÍA DE SANIDAD"])

    def test_months_weekdays_and_fixed_list_are_ignored(self):
        self.assertEqual(names("el próximo Lunes de Enero"), [])
        self.assertEqual(names("según el Boletín Oficial del Estado, en La Mirada"), [])
        self.assertEqual(names("La Mirada publica hoy"), [])
        self.assertEqual(names("lo publica la Base de Datos Nacional de Subvenciones"), [])
        self.assertEqual(names("en todo el Estado"), [])

    def test_initial_with_dot_stays_in_the_name(self):
        self.assertEqual(names("lo gana J. Campoamor, S.A., con"), ["J. Campoamor", "S.A"])

    def test_company_suffix_dot_can_end_the_sentence(self):
        found = names("lo gana Obras López, S.A. Esta empresa firmará")
        self.assertEqual(found, ["Obras López", "S.A"])

    def test_normalize(self):
        self.assertEqual(fidelity.normalize("J.CAMPOAMOR,S.A."), "j campoamor s a")
        self.assertEqual(fidelity.normalize("Conde-Pumpido  Tourón"), "conde pumpido touron")


class CorpusTest(unittest.TestCase):
    def test_numbers_read_in_both_formats(self):
        _, numbers_, _ = fidelity.build_corpus(
            article({"importe": 182059.39, "importe_texto": "182.059,39 euros", "n": "13.300"})
        )
        self.assertIn(Decimal("182059.39"), numbers_)
        self.assertIn(Decimal("13300"), numbers_)
        self.assertIn(Decimal("13.3"), numbers_)

    def test_written_millions_in_corpus(self):
        _, numbers_, _ = fidelity.build_corpus(article(text="un crédito de 1,2 millones de euros"))
        self.assertIn(Decimal("1200000"), numbers_)

    def test_texts_are_normalised(self):
        texts, _, _ = fidelity.build_corpus(article({"a": "J.CAMPOAMOR,S.A."}))
        self.assertIn(" j campoamor s a ", texts)


class CheckTest(unittest.TestCase):
    def test_faithful_text_has_no_failures(self):
        self.assertEqual(fidelity.check(FAITHFUL), [])

    def test_upper_case_corpus_name_supports_normalised_name(self):
        a = article(FACTS, body=["El contrato es para J. Campoamor, S.A. según el acta."])
        self.assertEqual(fidelity.check(a), [])

    def test_millions_supported_by_exact_amount(self):
        a = article({"importe": 1200000}, body=["El importe es de 1,2 millones de euros."])
        self.assertEqual(fidelity.check(a), [])

    def test_invented_number_is_one_failure(self):
        a = dict(FAITHFUL, body=FAITHFUL["body"] + ["El plazo de ejecución es de 36 meses."])
        self.assertEqual(fidelity.check(a), [("number", Decimal("36"), "body[2]")])

    def test_year_alone_must_be_in_corpus(self):
        a = dict(FAITHFUL, body=FAITHFUL["body"] + ["La licitación se publicó en 2025."])
        self.assertEqual(fidelity.check(a), [("number", Decimal("2025"), "body[2]")])

    def test_invented_date_is_one_failure(self):
        a = dict(FAITHFUL, subheadline="El contrato se firmó el 3 de diciembre de 2026.")
        self.assertEqual(fidelity.check(a), [("date", "2026-12-03", "subheadline")])

    def test_invented_company_is_one_failure(self):
        a = dict(FAITHFUL, body=FAITHFUL["body"] + ["La empresa subcontratará a Obras Pérez."])
        self.assertEqual(fidelity.check(a), [("name", "Obras Pérez", "body[2]")])

    def test_invented_party_is_a_failure(self):
        a = dict(FAITHFUL, headline="El alcalde del Partido Popular adjudica un contrato")
        self.assertEqual(fidelity.check(a), [("name", "Partido Popular", "headline")])

    def test_name_joined_by_y_supported_part_by_part(self):
        a = article(
            {"a": "don Juan Carlos Campo Moreno y don José María Macías Castaño"},
            body=["los magistrados Juan Carlos Campo Moreno y José María Macías Castaño votaron"],
        )
        self.assertEqual(fidelity.check(a), [])


class FixtureContentTest(unittest.TestCase):
    def setUp(self):
        self.articles = store.load_articles(CONTENT)
        self.published = [a for a in self.articles if a["status"] == "published"]

    def test_published_fixtures_pass_the_checker(self):
        self.assertGreaterEqual(len(self.published), 9)
        for a in self.published:
            with self.subTest(slug=a["slug"]):
                self.assertEqual(fidelity.check(a), [])

    def test_fixtures_cover_every_section_and_status(self):
        self.assertEqual({a["ambito"] for a in self.published}, set(taxonomy.AMBITOS))
        self.assertEqual({a["tema"] for a in self.published}, set(taxonomy.TEMAS))
        statuses = [a["status"] for a in self.articles]
        self.assertEqual(statuses.count("pending"), 1)
        self.assertEqual(statuses.count("rejected"), 1)

    def test_fixture_format(self):
        for a in self.published:
            with self.subTest(slug=a["slug"]):
                self.assertEqual(a["fingerprint"], store.fingerprint(a["facts"], a["text"]))
                self.assertTrue(a["slug"].endswith(store.make_slug("x", a["key"])[-6:]))
                self.assertLessEqual(len(a["headline"]), 110)
                words = sum(len(p.split()) for p in a["body"])
                self.assertTrue(150 <= words <= 450, words)
                self.assertTrue(3 <= len(a["body"]) <= 6)
                self.assertTrue("2026-11-25" <= a["date_published"][:10] <= "2026-11-29")
                self.assertEqual(
                    store.article_path(CONTENT, a).name, a["slug"] + ".json"
                )

    def test_rejected_fixture_fails_the_checker_as_recorded(self):
        rejected = next(a for a in self.articles if a["status"] == "rejected")
        found = [
            {"type": kind, "value": str(value), "field": field}
            for kind, value, field in fidelity.check(rejected)
        ]
        self.assertEqual(found, rejected["rejection"])


class VerifyCommandTest(unittest.TestCase):
    def run_verify(self, content):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = verify_fidelity.main(argparse.Namespace(content=str(content)))
        return code, out.getvalue()

    def test_fixtures_ok(self):
        code, out = self.run_verify(CONTENT)
        self.assertEqual((code, out.strip()), (0, "OK"))

    def test_failure_lines(self):
        bad = dict(FAITHFUL, created_at="2026-11-30T09:20:00+01:00")
        bad["body"] = bad["body"] + ["Lo firmó Obras Pérez."]
        pending = dict(bad, key="placsp:2", slug="pendiente-000000", status="pending")
        with tempfile.TemporaryDirectory() as tmp:
            store.save_article(tmp, bad)
            store.save_article(tmp, pending)
            code, out = self.run_verify(tmp)
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines(), ["prueba-000000\tbody[2]\tname\tObras Pérez"])


if __name__ == "__main__":
    unittest.main()
