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


if __name__ == "__main__":
    unittest.main()
