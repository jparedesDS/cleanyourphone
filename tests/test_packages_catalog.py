"""`catalog/packages.json`: loader, validator, names and per-phone filtering."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import catalog  # noqa: E402
import extra  # noqa: E402


def entry(package="com.example.app", **over):
    base = {
        "package": package,
        "brands": ["any"],
        "name": {"en": "Example", "es": "Ejemplo"},
        "what": {"en": "An example app.", "es": "Una app de ejemplo."},
        "breaks": {"en": "Nothing.", "es": "Nada."},
        "risk": "low",
        "depends_on": [],
        "needed_by": [],
        "alternative": None,
        "min_sdk": None,
        "sources": ["profiles/google/pixel-8.json"],
    }
    base.update(over)
    return base


def doc(*entries):
    return {"schema": 1, "entries": list(entries)}


class ValidateTests(unittest.TestCase):
    def check(self, data, **kw):
        return catalog.validate_packages(data, ads={"entries": []}, profile_list=[], **kw)

    def test_valid_seed_passes(self):
        data = catalog.load_packages()
        self.assertGreaterEqual(len(data["entries"]), 12)
        self.assertEqual(catalog.validate_packages(data), [])
        risks = {e["risk"] for e in data["entries"]}
        self.assertEqual(risks, set(catalog.RISKS))

    def test_rejects_missing_es_text(self):
        bad = entry(what={"en": "An example app."})
        errors = self.check(doc(bad))
        self.assertTrue(any("what is missing 'es'" in e for e in errors), errors)

    def test_rejects_duplicate_package(self):
        errors = self.check(doc(entry(), entry()))
        self.assertTrue(any("duplicate package" in e for e in errors), errors)

    def test_rejects_protected_package_at_any_risk(self):
        for risk in catalog.RISKS:
            errors = self.check(doc(entry("com.android.updater", risk=risk)))
            self.assertTrue(any("protected package" in e for e in errors), (risk, errors))

    def test_rejects_role_capable_package(self):
        for package in ("com.android.dialer", "com.google.android.inputmethod.latin"):
            errors = self.check(doc(entry(package, risk="expert")))
            self.assertTrue(any("role-capable" in e for e in errors), (package, errors))

    def test_rejects_low_when_in_a_profile_never_list(self):
        profile = {"id": "p", "never": [{"package": "com.example.app", "why": "x"}]}
        errors = catalog.validate_packages(doc(entry()), ads={"entries": []}, profile_list=[profile])
        self.assertTrue(any("never" in e for e in errors), errors)
        care = catalog.validate_packages(doc(entry(risk="care")), ads={"entries": []}, profile_list=[profile])
        self.assertEqual(care, [])

    def test_rejects_low_when_another_entry_depends_on_it(self):
        other = entry("com.example.other", risk="care", depends_on=["com.example.app"])
        errors = self.check(doc(entry(), other))
        self.assertTrue(any("depends on it" in e for e in errors), errors)

    def test_rejects_unknown_brand_key_and_risk(self):
        errors = self.check(doc(entry(brands=["nokia"], risk="safe")))
        self.assertTrue(any("unknown brand" in e for e in errors), errors)
        self.assertTrue(any("unknown risk" in e for e in errors), errors)

    def test_rejects_no_source(self):
        errors = self.check(doc(entry(sources=[])))
        self.assertTrue(any("at least one source" in e for e in errors), errors)

    def test_ads_overlap_must_be_low(self):
        ads = {"entries": [{"package": "com.example.app"}]}
        errors = catalog.validate_packages(doc(entry(risk="care")), ads=ads, profile_list=[])
        self.assertTrue(any("ads.json" in e for e in errors), errors)

    def test_ads_overlap_name_must_match(self):
        ads = {"entries": [{"package": "com.example.app", "name": {"en": "Example", "es": "Otro nombre"}}]}
        errors = catalog.validate_packages(doc(entry()), ads=ads, profile_list=[])
        self.assertTrue(any("name differs from ads.json" in e for e in errors), errors)
        same = {"entries": [{"package": "com.example.app", "name": {"en": "Example", "es": "Ejemplo"}}]}
        self.assertEqual(catalog.validate_packages(doc(entry()), ads=same, profile_list=[]), [])

    def test_profile_source_paths_exist(self):
        errors = self.check(doc(entry(sources=["profiles/nowhere/missing-phone.json"])))
        self.assertTrue(any("source file does not exist" in e for e in errors), errors)
        self.assertEqual(self.check(doc(entry(sources=["profiles/google/pixel-8.json"]))), [])
        shipped = catalog.load_packages()
        for item in shipped["entries"]:
            for source in item["sources"]:
                if source.startswith("profiles/"):
                    self.assertTrue((ROOT / source).is_file(), (item["package"], source))


VENDOR_PREFIXES = (
    "com.miui.", "com.xiaomi.", "com.samsung.", "com.sec.", "com.oplus.", "com.coloros.",
    "com.heytap.", "com.transsion.", "com.huawei.", "com.hihonor.", "com.vivo.", "com.motorola.",
)


class ShippedCatalogTests(unittest.TestCase):
    """Rules for the shipped `catalog/packages.json` content."""

    @classmethod
    def setUpClass(cls):
        cls.data = catalog.load_packages()
        cls.entries = cls.data["entries"]
        cls.device_profiles = set()
        for path in (ROOT / "profiles").rglob("*.json"):
            if path.name == "schema.json":
                continue
            profile = json.loads(path.read_text(encoding="utf-8"))
            if profile.get("verification") == "device":
                cls.device_profiles.add(path.relative_to(ROOT).as_posix())

    def test_catalog_has_at_least_250_entries(self):
        self.assertGreaterEqual(len(self.entries), 250)

    def test_every_low_entry_has_a_non_profile_source_or_a_device_profile_source(self):
        self.assertTrue(self.device_profiles)
        for item in self.entries:
            if item["risk"] != "low":
                continue
            ok = [s for s in item["sources"]
                  if not s.startswith("profiles/") or s in self.device_profiles]
            self.assertTrue(ok, f"{item['package']}: low needs a web source or a device profile")

    def test_any_entries_are_not_vendor_frameworks(self):
        for item in self.entries:
            if "any" in item["brands"]:
                self.assertFalse(item["package"].startswith(VENDOR_PREFIXES), item["package"])

    def test_shipped_catalog_validates(self):
        self.assertEqual(catalog.validate_packages(self.data), [])


class NameAndFilterTests(unittest.TestCase):
    def setUp(self):
        catalog.clear_name_cache()
        self.addCleanup(catalog.clear_name_cache)

    def test_name_for_order_ads_then_packages_then_package_id(self):
        ads = {"entries": [{"package": "com.a", "name": {"en": "Ads A", "es": "Anuncios A"}}]}
        pkgs = {"entries": [entry("com.a", name={"en": "Pkg A", "es": "Paq A"}),
                            entry("com.b", name={"en": "Pkg B", "es": "Paq B"})]}
        profs = [{"id": "p", "ask": [{"package": "com.c", "name": "Prof C"},
                                     {"package": "com.b", "name": "Prof B"}]}]
        with mock.patch.object(catalog, "load_ads", return_value=ads), \
                mock.patch.object(catalog, "load_packages", return_value=pkgs), \
                mock.patch.object(catalog.profiles, "load_profiles", return_value=profs):
            self.assertEqual(catalog.name_for("com.a"), "Ads A")
            self.assertEqual(catalog.name_for("com.a", "es"), "Anuncios A")
            self.assertEqual(catalog.name_for("com.b", "es"), "Paq B")
            self.assertEqual(catalog.name_for("com.c"), "Prof C")
            self.assertEqual(catalog.name_for("com.none"), "com.none")

    def test_packages_for_other_brand_only_any(self):
        data = doc(entry("com.a", brands=["any"]), entry("com.b", brands=["xiaomi"]),
                   entry("com.c", brands=["samsung", "any"]))
        got = [e["package"] for e in catalog.packages_for(data, "other", 34)]
        self.assertEqual(got, ["com.a", "com.c"])
        got = [e["package"] for e in catalog.packages_for(data, "xiaomi", 34)]
        self.assertEqual(got, ["com.a", "com.b", "com.c"])

    def test_packages_for_min_sdk(self):
        data = doc(entry("com.a", min_sdk=None), entry("com.b", min_sdk=23), entry("com.c", min_sdk=30))
        self.assertEqual([e["package"] for e in catalog.packages_for(data, "other", 22)], ["com.a"])
        self.assertEqual([e["package"] for e in catalog.packages_for(data, "other", 23)], ["com.a", "com.b"])
        self.assertEqual(len(catalog.packages_for(data, "other", 34)), 3)


class ValidateCommandTests(unittest.TestCase):
    def run_validate(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = extra.cmd_validate(SimpleNamespace())
        return rc, out.getvalue()

    def test_validate_command_reports_both_catalogs(self):
        rc, out = self.run_validate()
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"OK: \d+ profile\(s\) valid\.")
        self.assertRegex(out, r"OK: catalog valid \(\d+ ads, \d+ packages\)\.")

    def test_validate_command_fails_on_catalog_error(self):
        bad = copy.deepcopy(catalog.load_packages())
        bad["entries"].append(copy.deepcopy(bad["entries"][0]))
        with mock.patch.object(catalog, "load_packages", return_value=bad):
            rc, out = self.run_validate()
        self.assertEqual(rc, 1)
        self.assertIn("duplicate package", out)


if __name__ == "__main__":
    unittest.main()


class InstalledFlatProfilesTest(unittest.TestCase):
    """An installed CLI ships profiles flat (no brand folders); catalog sources must still resolve."""

    def test_catalog_valid_with_flat_installed_profiles(self):
        import shutil
        import tempfile
        from unittest import mock

        import profiles  # noqa: E402

        with tempfile.TemporaryDirectory() as tmp:
            flat = Path(tmp) / "profiles"
            flat.mkdir()
            for path in profiles.PROFILES_DIR.glob("*/*.json"):
                shutil.copy(path, flat / path.name)
            with mock.patch.object(profiles, "PROFILES_DIR", flat):
                errors = catalog.validate_packages(catalog.load_packages())
        self.assertEqual(errors, [])
