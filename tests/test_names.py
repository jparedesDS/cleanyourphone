"""Catalog names in plan, ads, bisect and report."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import adb  # noqa: E402
import bisect_search  # noqa: E402
import catalog  # noqa: E402
import profiles  # noqa: E402
import test_simulation as sim  # noqa: E402

MSA = "com.miui.msa.global"
UNKNOWN = "com.example.unlisted"


def profile():
    return {
        "id": "names-test", "brand": "Xiaomi", "model": "Test", "codename": "test", "android": ["14"],
        "fingerprint_regex": "test", "verification": "documented", "tested": [], "disable": [],
        "auto_apply": False, "never": [], "notes": "Names test.",
        "sources": [{"title": "t", "url": "https://example.com", "retrieved": "2026-01-01"}],
        "ask": [
            {"package": MSA, "why": "MSA: ads", "breaks": "nothing"},
            {"package": UNKNOWN, "why": "Thing: does stuff", "breaks": "nothing"},
        ],
    }


def phone():
    device = sim.device_for({"brand": "Xiaomi", "model": "Test", "codename": "test", "android": ["14"]})
    device.enabled.update({MSA, UNKNOWN})
    return device


def run_plan(device, *args):
    with mock.patch.object(profiles, "load_profile", return_value=profile()):
        return sim.run_cli(device, *args, "plan", "--profile", "names-test")


class NamesTests(unittest.TestCase):
    def test_plan_json_has_catalog_name(self):
        device = phone()
        with sim.simulated(device):
            code, out, err = run_plan(device, "--json")
        self.assertEqual(code, 0, err)
        row = next(r for r in json.loads(out)["rows"] if r["package"] == MSA)
        self.assertEqual(set(row["name"]), {"en", "es"})
        self.assertEqual(row["name"]["en"], "MIUI System Ads (MSA)")
        self.assertIn("why", row)  # existing keys stay

    def test_plan_json_without_entry_has_no_name_key(self):
        device = phone()
        with sim.simulated(device):
            code, out, err = run_plan(device, "--json")
        row = next(r for r in json.loads(out)["rows"] if r["package"] == UNKNOWN)
        self.assertNotIn("name", row)

    def test_plan_human_shows_name_and_package(self):
        device = phone()
        with sim.simulated(device):
            code, out, err = run_plan(device)
        self.assertIn(f"MIUI System Ads (MSA) ({MSA})", out)

    def test_bisect_labels_use_catalog_name(self):
        catalog.clear_name_cache()
        self.addCleanup(catalog.clear_name_cache)
        self.assertEqual(bisect_search.Names()(MSA), "MIUI System Ads (MSA)")

    def test_report_lists_names(self):
        device = phone()
        with sim.simulated(device):
            adb.save_applied(device.serial, {"packages": {MSA: {"why": "ads", "at": "t", "profile": "p"}}}) \
                if hasattr(adb, "save_applied") else None
            code, out, err = sim.run_cli(device, "--json", "report")
            self.assertEqual(code, 0, out + err)
            data = json.loads(out[out.index("{"):])
            text = Path(data["path"]).read_text(encoding="utf-8")
        self.assertIn(f"| MIUI System Ads (MSA) | `{MSA}` |", text)
        self.assertEqual(data["packages"][MSA]["name"]["en"], "MIUI System Ads (MSA)")
        self.assertEqual(data["packages"][MSA]["why"], "ads")


if __name__ == "__main__":
    unittest.main()
