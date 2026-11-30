import hashlib
import importlib.util
import json
import unittest
import urllib.parse
from pathlib import Path

from lamirada import images, taxonomy

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "commons-imageinfo.json"

_spec = importlib.util.spec_from_file_location("fetch_images", ROOT / "scripts" / "fetch_images.py")
fetch_images = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fetch_images)

SAMPLE = [
    {"id": "a-1", "tema": "contratos", "author": "Uno", "license": "CC0"},
    {"id": "a-2", "tema": "contratos", "author": "Dos", "license": "CC BY 2.0"},
    {"id": "a-3", "tema": "contratos", "author": "Tres", "license": "CC BY-SA 4.0"},
    {"id": "b-1", "tema": "tribunales", "author": "Cuatro", "license": "Public domain"},
]


class ChooseTest(unittest.TestCase):
    def test_deterministic_by_sha256_of_key(self):
        key = "boe:BOE-A-2026-24781"
        n = int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest(), "big") % 3
        self.assertEqual(images.choose("contratos", key, SAMPLE)["id"], f"a-{n + 1}")
        self.assertIs(images.choose("contratos", key, SAMPLE), images.choose("contratos", key, SAMPLE))

    def test_always_from_requested_tema(self):
        for i in range(50):
            self.assertEqual(images.choose("tribunales", f"k{i}", SAMPLE)["id"], "b-1")
            self.assertEqual(images.choose("contratos", f"k{i}", SAMPLE)["tema"], "contratos")

    def test_uses_more_than_one_image(self):
        ids = {images.choose("contratos", f"placsp:{i}", SAMPLE)["id"] for i in range(50)}
        self.assertGreater(len(ids), 1)

    def test_tema_without_images(self):
        self.assertIsNone(images.choose("politica", "k", SAMPLE))

    def test_real_credits_every_tema(self):
        credits = images.load_credits(ROOT)
        for tema in taxonomy.TEMAS:
            for i in range(20):
                key = f"bdns:{i}"
                img = images.choose(tema, key, credits)
                self.assertEqual(img["tema"], tema)
                self.assertEqual(img, images.choose(tema, key, credits))


class CreditsFileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.credits = images.load_credits(ROOT)

    def test_two_or_three_per_tema(self):
        for tema in taxonomy.TEMAS:
            count = sum(1 for img in self.credits if img["tema"] == tema)
            self.assertGreaterEqual(count, 2, tema)
            self.assertLessEqual(count, 3, tema)

    def test_only_known_temas_and_unique_ids(self):
        ids = [img["id"] for img in self.credits]
        self.assertEqual(len(ids), len(set(ids)))
        for img in self.credits:
            self.assertIn(img["tema"], taxonomy.TEMAS)

    def test_entries(self):
        fields = {
            "id", "tema", "file", "file_small", "width", "height", "alt",
            "author", "license", "license_url", "source_url",
        }
        for img in self.credits:
            with self.subTest(img["id"]):
                self.assertEqual(set(img), fields)
                self.assertTrue(fetch_images.license_allowed(img["license"]), img["license"])
                if img["license"].startswith("CC BY"):
                    self.assertTrue(img["license_url"].startswith(("http://", "https://")))
                self.assertTrue(img["author"].strip())
                self.assertNotIn("<", img["author"])
                self.assertTrue(img["alt"].strip())
                url = urllib.parse.urlsplit(img["source_url"])
                self.assertEqual(url.scheme, "https")
                self.assertEqual(url.netloc, "commons.wikimedia.org")
                self.assertTrue(url.path.startswith("/wiki/File:"))
                big = ROOT / img["file"]
                small = ROOT / img["file_small"]
                self.assertTrue(big.is_file(), img["file"])
                self.assertTrue(small.is_file(), img["file_small"])
                self.assertEqual(fetch_images.jpeg_size(big.read_bytes()), (img["width"], img["height"]))
                self.assertGreaterEqual(img["width"], 1200)
                self.assertGreater(img["width"], img["height"])
                small_width, _ = fetch_images.jpeg_size(small.read_bytes())
                self.assertLess(small_width, img["width"])


class CreditTextTest(unittest.TestCase):
    def test_credit_text(self):
        img = {"author": "Diego Delso", "license": "CC BY-SA 4.0"}
        self.assertEqual(images.credit_text(img), "Foto: Diego Delso / Wikimedia Commons, CC BY-SA 4.0")


class FetchScriptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.response = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cls.found = fetch_images.candidates(cls.response)

    def test_license_allowed(self):
        for name in ["CC0", "Public domain", "CC BY 2.0", "CC BY 4.0", "CC BY-SA 3.0", "CC BY-SA 3.0 es"]:
            self.assertTrue(fetch_images.license_allowed(name), name)
        for name in ["Attribution", "GFDL", "CC BY-NC 2.0", "CC BY-NC-SA 4.0", "CC BY-ND 4.0", "", None]:
            self.assertFalse(fetch_images.license_allowed(name), name)

    def test_candidates_filter_fixture(self):
        self.assertEqual(
            [c["title"] for c in self.found],
            [
                "File:Ouverture des Cortès, Madrid, a la fin du discours du Roi, "
                "les députés poussent le cri «Mort aux carlistes», de Vierge.jpg",
                "File:Madrid - Senado de España 2.jpg",
                "File:Palacio del Senado - Madrid - 20250920 002.jpg",
            ],
        )
        titles = {c["title"] for c in self.found}
        self.assertNotIn("File:Madrid snowbound.jpg", titles)  # license "Attribution"
        self.assertNotIn("File:Madrid - Senado de España 3.jpg", titles)  # portrait
        self.assertEqual([c["license"] for c in self.found], ["Public domain", "CC0", "CC BY-SA 4.0"])

    def test_artist_html_cleaned(self):
        authors = [c["author"] for c in self.found]
        self.assertEqual(
            authors,
            ["Vicente Urrabieta / Samuel Urrabieta / Daniel Vierge", "Zarateman", "Américo Toledano"],
        )

    def test_candidate_urls(self):
        last = self.found[-1]
        self.assertEqual(last["license_url"], "https://creativecommons.org/licenses/by-sa/4.0")
        self.assertTrue(last["source_url"].startswith("https://commons.wikimedia.org/wiki/File:"))
        self.assertIn("/1280px-", last["thumb_url"])
        self.assertEqual(urllib.parse.urlsplit(last["thumb_url"]).query, "")

    def test_clean_html(self):
        value = '<style>.x{color:red}</style><a href="//x">Ana &amp; Luis</a>\n <b>Pérez</b>'
        self.assertEqual(fetch_images.clean_html(value), "Ana & Luis Pérez")

    def test_jpeg_size(self):
        sof = b"\xff\xc0\x00\x11\x08" + (720).to_bytes(2, "big") + (1280).to_bytes(2, "big") + b"\x03" + b"\x00" * 9
        app0 = b"\xff\xe0\x00\x10" + b"JFIF\x00" + b"\x00" * 9
        self.assertEqual(fetch_images.jpeg_size(b"\xff\xd8" + app0 + sof + b"\xff\xd9"), (1280, 720))
        with self.assertRaises(ValueError):
            fetch_images.jpeg_size(b"\x89PNG")


if __name__ == "__main__":
    unittest.main()
