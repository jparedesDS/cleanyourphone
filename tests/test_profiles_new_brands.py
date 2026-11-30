"""Wave B documented profiles for Oppo, Realme, Vivo, Tecno, Infinix, Honor and Motorola.

The candidate note (docs/superpowers/notes/wave-b-profile-candidates.md) is the source of truth:
a brand with at least one "profile" row must ship that documented profile, and a brand without
a usable dump is listed as skipped instead of failing.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import catalog  # noqa: E402
import profiles  # noqa: E402
import protected  # noqa: E402

NOTE = ROOT / "docs" / "superpowers" / "notes" / "wave-b-profile-candidates.md"
NEW_BRANDS = ("oppo", "realme", "vivo", "tecno", "infinix", "honor", "motorola")
PROFILE_CELL = re.compile(r"profile `(profiles/[a-z0-9-]+/[a-z0-9-]+\.json)`")


def candidate_rows():
    """Yield (brand, outcome) for each table row of the candidate note."""
    for line in NOTE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|") or line.startswith("|---") or line.startswith("| Brand"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue
        yield cells[0].lower(), cells[-1]


class NewBrandProfilesTest(unittest.TestCase):
    def test_note_covers_every_new_brand(self):
        brands = {brand for brand, _ in candidate_rows()}
        for brand in NEW_BRANDS:
            self.assertIn(brand, brands, f"{brand} is neither profiled nor listed as skipped")

    def test_each_new_brand_has_a_documented_profile(self):
        by_brand = {}
        for brand, outcome in candidate_rows():
            match = PROFILE_CELL.search(outcome)
            if match:
                by_brand.setdefault(brand, []).append(match.group(1))
        self.assertTrue(by_brand, "the candidate note lists no profile at all")
        for brand, paths in by_brand.items():
            self.assertIn(brand, NEW_BRANDS)
            for rel in paths:
                with self.subTest(profile=rel):
                    path = ROOT / rel
                    self.assertTrue(path.is_file(), f"{rel} is listed but missing")
                    profile = json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual(profiles.validate_profile(profile), [])
                    self.assertEqual(profile["verification"], "documented")
                    self.assertIs(profile["auto_apply"], False)
                    self.assertEqual(profile["tested"], [])
                    self.assertEqual(profile["disable"], [])
                    self.assertTrue(profile["ask"])
                    self.assertEqual(catalog.brand_key({"brand": profile["brand"]}),
                                     catalog.brand_key({"brand": brand}))
                    self.assertNotEqual(catalog.brand_key({"brand": profile["brand"]}), "other")
                    urls = [source["url"] for source in profile["sources"]]
                    self.assertTrue(any("/all_files.txt" in url for url in urls), urls)

    def test_ask_never_holds_a_protected_or_role_package(self):
        for brand, outcome in candidate_rows():
            match = PROFILE_CELL.search(outcome)
            if not match:
                continue
            profile = json.loads((ROOT / match.group(1)).read_text(encoding="utf-8"))
            never = {row["package"] for row in profile["never"]}
            for row in profile["ask"]:
                package = row["package"]
                with self.subTest(profile=profile["id"], package=package):
                    self.assertFalse(protected.is_protected(package))
                    self.assertNotIn(package, catalog.ROLE_CAPABLE)
                    self.assertNotIn(package, never)
                    self.assertTrue(row["why"].strip() and row["breaks"].strip())

    def test_every_ask_package_has_dump_evidence(self):
        """The note's evidence section names the dump path behind each ask package."""
        sections = {}
        current = None
        for line in NOTE.read_text(encoding="utf-8").splitlines():
            heading = re.match(r"^### `(profiles/[a-z0-9-]+/[a-z0-9-]+\.json)`", line)
            if heading:
                current = sections.setdefault(heading.group(1), {})
                continue
            row = re.match(r"^- `([A-Za-z0-9_.]+)`: (\S.*)$", line)
            if row and current is not None:
                current[row.group(1)] = row.group(2)
        for _, outcome in candidate_rows():
            match = PROFILE_CELL.search(outcome)
            if not match:
                continue
            rel = match.group(1)
            profile = json.loads((ROOT / rel).read_text(encoding="utf-8"))
            self.assertIn(rel, sections, f"{rel} has no evidence section")
            for row in profile["ask"]:
                with self.subTest(profile=rel, package=row["package"]):
                    self.assertIn(row["package"], sections[rel])

    def test_ask_text_matches_the_catalog(self):
        entries = {e["package"]: e for e in json.loads(
            (ROOT / "catalog" / "packages.json").read_text(encoding="utf-8"))["entries"]}
        for _, outcome in candidate_rows():
            match = PROFILE_CELL.search(outcome)
            if not match:
                continue
            profile = json.loads((ROOT / match.group(1)).read_text(encoding="utf-8"))
            for row in profile["ask"]:
                entry = entries.get(row["package"])
                with self.subTest(profile=profile["id"], package=row["package"]):
                    self.assertIsNotNone(entry, "an ask package needs a catalog entry")
                    self.assertEqual(row["why"], entry["what"]["en"])
                    self.assertEqual(row["breaks"], entry["breaks"]["en"])

    def test_never_lists_the_core_and_role_packages_every_dump_ships(self):
        """Every one of these phones ships these packages (checked in all 19 dumps' all_files.txt),
        so each profile must keep them under never, plus a launcher role package."""
        core = {
            "com.android.systemui", "com.android.settings", "com.android.settings.intelligence",
            "com.android.shell", "com.android.se", "com.android.vending", "com.google.android.gms",
            "com.google.android.networkstack", "com.google.android.packageinstaller",
            "com.android.server.telecom", "com.android.mms.service",
            "com.android.providers.telephony", "com.android.providers.contacts",
            "com.android.providers.settings", "com.android.carrierdefaultapp",
            "com.android.certinstaller", "com.google.android.apps.messaging",
        }
        launchers = {p for p in catalog.ROLE_CAPABLE if "launcher" in p.lower()}
        seen = 0
        for _, outcome in candidate_rows():
            match = PROFILE_CELL.search(outcome)
            if not match:
                continue
            profile = json.loads((ROOT / match.group(1)).read_text(encoding="utf-8"))
            never = {row["package"] for row in profile["never"]}
            seen += 1
            with self.subTest(profile=profile["id"]):
                self.assertEqual(sorted(core - never), [])
                self.assertTrue(never & launchers, "no launcher role package in never")
                for package in never:
                    self.assertTrue(protected.is_protected(package) or package in catalog.ROLE_CAPABLE, package)
        self.assertGreater(seen, 0)

    def test_skipped_rows_say_why(self):
        for brand, outcome in candidate_rows():
            if PROFILE_CELL.search(outcome):
                continue
            with self.subTest(brand=brand):
                self.assertTrue(outcome.lower().startswith("skipped"), outcome)
                self.assertGreater(len(outcome), len("skipped"), "a skip needs a reason")


class MotorolaLiveWallpaperNameTest(unittest.TestCase):
    def test_no_entry_uses_the_wrong_live_wallpaper_package(self):
        """Motorola's package is com.motorola.livewallpaper3 (the privapp XML declares it)."""
        wrong = "com.motorola.livewallpaper"
        entries = json.loads((ROOT / "catalog" / "packages.json").read_text(encoding="utf-8"))["entries"]
        self.assertNotIn(wrong, [e["package"] for e in entries])
        for path in sorted((ROOT / "profiles").rglob("*.json")):
            profile = json.loads(path.read_text(encoding="utf-8"))
            for key in ("disable", "ask", "never"):
                with self.subTest(profile=path.name, section=key):
                    self.assertNotIn(wrong, [r["package"] for r in profile.get(key, [])])


if __name__ == "__main__":
    unittest.main()
