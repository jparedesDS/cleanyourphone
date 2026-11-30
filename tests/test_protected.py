import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import protected  # noqa: E402

EXACT_NAMES = (
    "com.xiaomi.finddevice",
    "com.miui.core",
    "com.android.location.fused",
    "com.google.android.verifier",
    "com.samsung.android.settingshelper",
    "com.samsung.android.ese",
    "com.oplus.exsystemservice",
    "com.zte.linkspeedup",
    "com.android.updater",
    "com.wssyncmldm",
    "com.motorola.ccc.ota",
    "com.oplus.cota",
)

PREFIX_SAMPLES = (
    "com.samsung.android.timezone.data_R",
    "com.samsung.android.timezone.sdk",
    "com.android.uwb",
    "com.android.uwb.resources",
    "com.android.overlay.circletosearch",
    "com.google.android.networkstack.tethering",
)


class ExpandedProtectedTests(unittest.TestCase):
    def test_exact_entries(self):
        for package in EXACT_NAMES:
            with self.subTest(package=package):
                self.assertIsNotNone(protected.reason(package))

    def test_prefix_entries(self):
        for package in PREFIX_SAMPLES:
            with self.subTest(package=package):
                self.assertIsNotNone(protected.reason(package))

    def test_suffix_needs_the_dot(self):
        self.assertIsNotNone(protected.reason("com.example.foo.resources"))
        self.assertIsNone(protected.reason("com.example.resourcesapp"))
        self.assertIsNone(protected.reason("com.example.myresources"))

    def test_patterns_include_suffix(self):
        self.assertIn(".resources", [p for p, _ in protected.patterns()])
        self.assertIn(".resources", protected.SUFFIXES)


class PlainWhyTests(unittest.TestCase):
    def test_finddevice_reason_is_plain(self):
        self.assertIn("bootloop", protected.reason("com.xiaomi.finddevice"))

    def test_reasons_have_no_source_paths_or_urls(self):
        reasons = list(protected.EXACT.values()) + list(protected.PREFIXES.values())
        for text in reasons:
            self.assertNotIn("profiles/", text)
            self.assertNotIn("http", text)
            self.assertNotIn("UAD-ng", text)
        self.assertNotIn("profiles/", protected.reason("com.android.updater"))

    def test_profile_why_texts_have_no_internal_noise(self):
        import profiles
        for profile in profiles.load_profiles():
            for section in ("disable", "ask", "never"):
                for item in profile.get(section, []) or []:
                    why = str(item.get("why", "")) if isinstance(item, dict) else ""
                    with self.subTest(profile=profile["id"], package=item.get("package")):
                        self.assertFalse(why.startswith("Protected by CleanYourPhone"), why)
                        self.assertNotIn("(profiles/", why)


if __name__ == "__main__":
    unittest.main()
