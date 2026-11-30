"""`catalog/packages.json`: loader, validator, names and per-phone filtering."""

from __future__ import annotations

import contextlib
import copy
import io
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
