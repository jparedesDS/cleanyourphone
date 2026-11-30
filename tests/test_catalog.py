import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import catalog  # noqa: E402
import protected  # noqa: E402


def _text(en: str, es: str) -> dict:
    return {"en": en, "es": es}


def _sample() -> dict:
    return {
        "schema": 1,
        "entries": [
            {
                "package": "com.example.ads",
                "brands": ["xiaomi"],
                "kind": "ads",
                "name": _text("Example Ads", "Anuncios de ejemplo"),
                "what": _text("Shows ads.", "Muestra anuncios."),
                "breaks": _text("Nothing you use.", "Nada que uses."),
                "default": "disable",
                "sources": ["https://example.org/ads"],
            },
            {
                "package": "com.example.stub",
                "brands": ["any"],
                "kind": "preload_stub",
                "name": _text("Example Stub", "Instalador de ejemplo"),
                "what": _text("Installs apps.", "Instala apps."),
                "breaks": _text("Nothing.", "Nada."),
                "default": "disable",
                "sources": ["https://example.org/stub"],
            },
            {
                "package": "com.example.browser",
                "brands": ["xiaomi"],
                "kind": "notification_spam",
                "name": _text("Example Browser", "Navegador de ejemplo"),
                "what": _text("Sends offers.", "Envía ofertas."),
                "breaks": _text("No more offers.", "Ya no hay ofertas."),
                "default": "silence",
                "sources": ["https://example.org/browser"],
            },
            {
                "package": "com.example.samsungonly",
                "brands": ["samsung"],
                "kind": "store",
                "name": _text("Example Store", "Tienda de ejemplo"),
                "what": _text("A store.", "Una tienda."),
                "breaks": _text("Store updates.", "Actualizaciones de la tienda."),
                "default": "disable",
                "sources": ["https://example.org/store"],
            },
        ],
        "guides": [
            {
                "brand": "xiaomi",
                "title": _text("Turn off ads", "Quitar anuncios"),
                "steps": {"en": ["Open Settings."], "es": ["Abre Ajustes."]},
                "open": [{"package": "com.example.ads", "screen": "app"}],
            }
        ],
    }


class ShippedCatalogTest(unittest.TestCase):
    def test_shipped_catalog_is_valid(self):
        self.assertEqual(catalog.validate_ads(catalog.load_ads()), [])

    def test_shipped_profile_sources_name_the_package(self):
        """A profile cited as a source must exist and list the package (so it is on real firmware)."""
        for entry in catalog.load_ads()["entries"]:
            for source in entry["sources"]:
                if not source.startswith("profiles/"):
                    continue
                path = ROOT / source
                self.assertTrue(path.is_file(), f"{entry['package']}: missing {source}")
                profile = json.loads(path.read_text(encoding="utf-8"))
                listed = {
                    row["package"] if isinstance(row, dict) else row
                    for key in ("disable", "ask", "never")
                    for row in profile.get(key, [])
                }
                self.assertIn(entry["package"], listed, f"{entry['package']} not in {source}")

    def test_shipped_catalog_covers_each_brand(self):
        data = catalog.load_ads()
        brands = {b for entry in data["entries"] for b in entry["brands"]}
        for brand in ("xiaomi", "samsung", "oplus", "motorola", "transsion", "huawei", "vivo", "any"):
            self.assertIn(brand, brands)
        guided = {g["brand"] for g in data["guides"]}
        for brand in ("xiaomi", "samsung", "oplus", "motorola", "transsion"):
            self.assertIn(brand, guided)


class ValidateRejectsTest(unittest.TestCase):
    def assertRejected(self, data, needle):
        errors = catalog.validate_ads(data)
        self.assertTrue(errors, "expected an error")
        self.assertTrue(any(needle in e for e in errors), errors)

    def test_sample_is_valid(self):
        self.assertEqual(catalog.validate_ads(_sample()), [])

    def test_validate_rejects(self):
        data = _sample()
        del data["entries"][0]["what"]["es"]
        self.assertRejected(data, "what")

        data = _sample()
        data["entries"][0]["package"] = "com.android.systemui"
        self.assertIsNotNone(protected.reason("com.android.systemui"))
        self.assertRejected(data, "protected")

        data = _sample()
        data["entries"][0]["package"] = "com.example..bad name"
        self.assertRejected(data, "invalid package")

        data = _sample()
        data["entries"][0]["sources"] = []
        self.assertRejected(data, "source")

        data = _sample()
        data["entries"].append(copy.deepcopy(data["entries"][0]))
        self.assertRejected(data, "duplicate")

        data = _sample()
        data["guides"][0]["open"][0]["package"] = "com.example.notincatalog"
        self.assertRejected(data, "not in entries")

        data = _sample()
        data["entries"][0]["kind"] = "malware"
        self.assertRejected(data, "kind")

        data = _sample()
        data["entries"][0]["default"] = "uninstall"
        self.assertRejected(data, "default")


class BrandKeyTest(unittest.TestCase):
    def test_brand_key(self):
        self.assertEqual(catalog.brand_key({"brand": "Redmi", "manufacturer": "Xiaomi"}), "xiaomi")
        self.assertEqual(catalog.brand_key({"brand": "realme", "manufacturer": "realme"}), "oplus")
        self.assertEqual(catalog.brand_key({"brand": "Infinix", "manufacturer": "INFINIX"}), "transsion")
        self.assertEqual(catalog.brand_key({"brand": "HONOR", "manufacturer": "HONOR"}), "huawei")
        self.assertEqual(catalog.brand_key({"brand": "Nokia", "manufacturer": "HMD Global"}), "other")
        self.assertEqual(catalog.brand_key({"brand": "", "manufacturer": "samsung"}), "samsung")
        self.assertEqual(catalog.brand_key({}), "other")


class AdsRowsTest(unittest.TestCase):
    def test_ads_rows_filters(self):
        data = _sample()
        enabled = {"com.example.ads", "com.example.stub", "com.example.samsungonly", "com.example.browser"}

        def blocked(pkg):
            return "role holder: browser" if pkg == "com.example.browser" else None

        rows = catalog.ads_rows(data, enabled - {"com.example.ads"}, "xiaomi", "es", lambda p: None)
        self.assertNotIn("com.example.ads", [r["package"] for r in rows])  # disabled / not installed

        rows = catalog.ads_rows(data, enabled, "xiaomi", "es", blocked)
        packages = [r["package"] for r in rows]
        self.assertNotIn("com.example.browser", packages)  # blocked (protected / role)
        self.assertNotIn("com.example.samsungonly", packages)  # other brand
        self.assertIn("com.example.stub", packages)  # "any"
        self.assertEqual(packages, ["com.example.ads", "com.example.stub"])  # kind order
        first = rows[0]
        self.assertEqual(
            first,
            {
                "package": "com.example.ads",
                "kind": "ads",
                "action": "disable",
                "name": "Anuncios de ejemplo",
                "what": "Muestra anuncios.",
                "breaks": "Nada que uses.",
            },
        )

        rows = catalog.ads_rows(data, enabled, "xiaomi", "en", lambda p: None)
        browser = [r for r in rows if r["package"] == "com.example.browser"][0]
        self.assertEqual(browser["action"], "silence")
        self.assertEqual(browser["name"], "Example Browser")

    def test_guides_for(self):
        guides = catalog.guides_for(_sample(), "xiaomi", "es")
        self.assertEqual(
            guides,
            [
                {
                    "brand": "xiaomi",
                    "title": "Quitar anuncios",
                    "steps": ["Abre Ajustes."],
                    "open": [{"package": "com.example.ads", "screen": "app"}],
                }
            ],
        )
        self.assertEqual(catalog.guides_for(_sample(), "samsung", "es"), [])
        self.assertEqual(catalog.guides_for(_sample(), "xiaomi", "fr")[0]["title"], "Turn off ads")


class StoreFallbackTest(unittest.TestCase):
    def _store_data(self):
        data = _sample()
        data["entries"][3]["brands"] = ["xiaomi"]
        data["entries"][3]["silence_unless_enabled"] = "com.android.vending"
        return data

    def test_store_disabled_when_play_is_enabled(self):
        data = self._store_data()
        self.assertEqual(catalog.validate_ads(data), [])
        rows = catalog.ads_rows(data, {"com.example.samsungonly", "com.android.vending"}, "xiaomi", "en", lambda p: None)
        self.assertEqual(rows[0]["action"], "disable")

    def test_store_silenced_without_play(self):
        rows = catalog.ads_rows(self._store_data(), {"com.example.samsungonly"}, "xiaomi", "en", lambda p: None)
        self.assertEqual(rows[0]["action"], "silence")

    def test_validator_rejects_bad_fallback(self):
        data = self._store_data()
        data["entries"][3]["silence_unless_enabled"] = "not a package"
        errors = catalog.validate_ads(data)
        self.assertTrue(any("silence_unless_enabled" in e for e in errors), errors)

    def test_shipped_stores_keep_play_fallback(self):
        for entry in catalog.load_ads()["entries"]:
            if entry["kind"] == "store" and entry["default"] == "disable":
                self.assertEqual(entry.get("silence_unless_enabled"), "com.android.vending", entry["package"])


class CatalogDirTest(unittest.TestCase):
    def test_repo_dir_needs_ads_json_and_user_base_is_a_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            (repo / "catalog").mkdir(parents=True)  # a catalog/ without ads.json is not accepted
            userbase = Path(tmp) / "userbase"
            shared = userbase / "share" / "cleanyourphone" / "catalog"
            shared.mkdir(parents=True)
            missing = str(Path(tmp) / "missing")
            env = {k: v for k, v in os.environ.items() if k != "CLEANYOURPHONE_CATALOG"}
            with mock.patch.dict(os.environ, env, clear=True),                     mock.patch.object(catalog, "ROOT", repo),                     mock.patch.object(catalog.sysconfig, "get_path", return_value=missing),                     mock.patch.object(catalog.sys, "prefix", missing),                     mock.patch.object(catalog.site, "getuserbase", return_value=str(userbase)):
                self.assertEqual(catalog._catalog_dir(), shared)

    def test_catalog_dir_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"CLEANYOURPHONE_CATALOG": tmp}):
                self.assertEqual(catalog._catalog_dir(), Path(tmp))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CLEANYOURPHONE_CATALOG", None)
            self.assertEqual(catalog._catalog_dir(), ROOT / "catalog")

    def test_load_ads_reports_bad_json_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "ads.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                catalog.load_ads(bad)
            self.assertIn(str(bad), str(ctx.exception))


class FinalReviewTests(unittest.TestCase):
    def test_guide_for_any_brand_is_rejected(self):
        # guides_for matches one brand exactly, so a guide for "any" would never be shown.
        data = _sample()
        data["guides"][0]["brand"] = "any"
        errors = catalog.validate_ads(data)
        self.assertTrue(any("guides[0]" in e and "any" in e for e in errors), errors)
        self.assertEqual(catalog.guides_for(data, "xiaomi", "en"), [])


if __name__ == "__main__":
    unittest.main()
