import tempfile
import unittest
from pathlib import Path

from lamirada import config

ROOT = Path(__file__).resolve().parent.parent
SITE_TOML = ROOT / "config" / "site.toml"


class LoadConfigTest(unittest.TestCase):
    def test_real_site_toml_has_every_key(self):
        cfg = config.load(SITE_TOML)
        for table, keys in config.REQUIRED.items():
            for key in keys:
                self.assertIn(key, cfg[table], f"{table}.{key}")
        self.assertEqual(cfg["site"]["timezone"], "Europe/Madrid")
        self.assertEqual(cfg["ai"]["model"], "openai/gpt-oss-120b")
        self.assertEqual(cfg["ai"]["max_articles_per_day"], 12)
        self.assertEqual(cfg["deploy"]["production_branch"], "main")
        self.assertEqual(cfg["adsense"]["publisher_id"], "")

    def test_missing_key_is_named(self):
        lines = SITE_TOML.read_text(encoding="utf-8").splitlines()
        kept = [l for l in lines if not l.startswith("production_branch")]
        self.assertEqual(len(kept), len(lines) - 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "site.toml"
            path.write_text("\n".join(kept) + "\n", encoding="utf-8")
            with self.assertRaises(config.ConfigError) as ctx:
                config.load(path)
        self.assertIn("deploy.production_branch", str(ctx.exception))
        self.assertEqual(ctx.exception.missing, ["deploy.production_branch"])

    def test_missing_table_names_all_its_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "site.toml"
            path.write_text('[site]\nname = "La Mirada"\n', encoding="utf-8")
            with self.assertRaises(config.ConfigError) as ctx:
                config.load(path)
        self.assertIn("github.workflow", ctx.exception.missing)
        self.assertNotIn("site.name", ctx.exception.missing)


if __name__ == "__main__":
    unittest.main()
