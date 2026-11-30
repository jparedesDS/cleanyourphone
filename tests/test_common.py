"""`common` on the fake ADB transport."""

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
import test_simulation as sim  # noqa: E402

MSA = "com.miui.msa.global"  # xiaomi, low
MIPICKS = "com.xiaomi.mipicks"  # xiaomi, low
FEEDBACK = "com.google.android.feedback"  # any, low
TIPS = "com.samsung.android.app.tips"  # samsung, low
MANGO = "com.google.android.apps.youtube.mango"  # any, care
SETUP = "com.google.android.setupwizard"  # any, expert
ANDROID_5 = "Android 5: CleanYourPhone can only show a report on this phone; it cannot turn apps off without root."


def phone(brand="Xiaomi", sdk=34):
    profile = {"brand": brand, "model": "Test", "codename": "test", "android": ["14"]}
    device = sim.device_for(profile, serial="C1")
    device.props["ro.build.version.sdk"] = str(sdk)
    device.enabled.update({MSA, MIPICKS, FEEDBACK, TIPS, MANGO, SETUP})
    return device


def common(device, *args):
    return sim.run_cli(device, "common", "--json", *args)


def packages(out):
    return [row["package"] for row in json.loads(out)["rows"]]


class CommonTests(unittest.TestCase):
    def test_lists_only_installed_enabled_low_rows(self):
        device = phone()
        device.enabled.discard(MIPICKS)  # not installed
        with sim.simulated(device, backup=False):
            code, out, err = common(device)
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(set(packages(out)), {MSA, FEEDBACK})
        self.assertEqual((data["brand"], data["sdk"], data["tested_android"]), ("xiaomi", 34, True))
        row = data["rows"][0]
        self.assertEqual(set(row), {"package", "name", "what", "breaks", "risk", "alternative"})
        self.assertEqual(set(row["name"]), {"en", "es"})
        self.assertEqual({r["risk"] for r in data["rows"]}, {"low"})

    def test_lists_preloads_that_are_not_system_apps(self):
        """Many brands preload removable (`pm list packages -3`) apps; `common` must still list them."""
        device = phone()
        device.user_installed.add(FEEDBACK)  # preloaded, but not in `pm list packages -s`
        with sim.simulated(device, backup=False):
            code, out, err = common(device)
        self.assertEqual(code, 0, err)
        self.assertIn(FEEDBACK, packages(out))

    def test_all_adds_care_and_expert(self):
        device = phone()
        with sim.simulated(device, backup=False):
            code, out, err = common(device, "--all")
        self.assertEqual(code, 0, err)
        rows = json.loads(out)["rows"]
        self.assertTrue({MANGO, SETUP, MSA} <= set(packages(out)))
        order = {"low": 0, "care": 1, "expert": 2}
        keys = [(order[r["risk"]], r["name"]["en"].lower()) for r in rows]
        self.assertEqual(keys, sorted(keys))

    def test_excludes_protected_role_holder_keyboard_never_kept_and_changed(self):
        def holder(d):
            d.roles["SMS"] = [MSA]

        def keyboard(d):
            d.ime = MSA

        def disabled(d):
            d.enabled.discard(MSA)
            d.disabled.add(MSA)

        cases = {"role holder": holder, "keyboard": keyboard, "disabled now": disabled}
        for name, setup in cases.items():
            with self.subTest(name):
                device = phone()
                setup(device)
                with sim.simulated(device, backup=False):
                    code, out, err = common(device)
                self.assertEqual(code, 0, err)
                self.assertNotIn(MSA, packages(out))
                self.assertIn(MIPICKS, packages(out))
        with self.subTest("protected"):
            import protected  # noqa: E402

            device = phone()
            with sim.simulated(device, backup=False):
                code, out, err = common(device)
                self.assertIn(MSA, packages(out))  # listed when not flagged
                flag = lambda package: "test: protected" if package == MSA else None  # noqa: E731
                # Validation also uses protected.reason, so skip it: this tests the runtime check.
                with mock.patch.object(protected, "reason", side_effect=flag), mock.patch(
                    "common._load_valid_packages", return_value=catalog.load_packages()
                ):
                    code, out, err = common(device)
            self.assertEqual(code, 0, err)
            self.assertNotIn(MSA, packages(out))
            self.assertIn(MIPICKS, packages(out))
        with self.subTest("never"):
            device = phone()
            with mock.patch("profiles.never_for_phone", return_value={MSA}):
                with sim.simulated(device, backup=False):
                    code, out, err = common(device)
            self.assertNotIn(MSA, packages(out))
            self.assertIn(MIPICKS, packages(out))
        with self.subTest("kept by bisect"):
            device = phone()
            with sim.simulated(device, backup=False):
                adb.save_applied(device.serial, {"packages": {}, "kept": {
                    MSA: {"at": "2026-11-29T10:00:00+00:00", "reason": bisect_search.FOUND_REASON, "kind": "disabled"}}})
                code, out, err = common(device)
            self.assertNotIn(MSA, packages(out))
            self.assertIn(MIPICKS, packages(out))
        for section in ("packages", "silenced"):
            with self.subTest(f"journal {section}"):
                device = phone()
                with sim.simulated(device, backup=False):
                    adb.save_applied(device.serial, {"packages": {}, "silenced": {}, section: {MSA: {"at": "x"}}})
                    code, out, err = common(device)
                self.assertNotIn(MSA, packages(out))
                self.assertIn(MIPICKS, packages(out))

    def test_role_holder_that_is_a_low_entry_is_not_listed(self):
        device = phone()
        device.roles["HOME"] = [FEEDBACK]
        with sim.simulated(device, backup=False):
            code, out, err = common(device)
        self.assertEqual(code, 0, err)
        self.assertNotIn(FEEDBACK, packages(out))

    def test_other_brand_sees_only_any_rows(self):
        device = phone(brand="Fairphone")
        with sim.simulated(device, backup=False):
            code, out, err = common(device)
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["brand"], "other")
        self.assertEqual(packages(out), [FEEDBACK])

    def test_unreadable_roles_exit_2(self):
        device = phone()
        with sim.simulated(device, backup=False):
            with mock.patch("adb.role_holders", side_effect=adb.AdbError("boom")):
                code, out, err = common(device)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("cannot read the current role holders or keyboard: boom. Refusing to suggest changes.", err)

    def test_sdk_22_exits_2_with_android_5_text(self):
        device = phone(sdk=22)
        with sim.simulated(device, backup=False):
            code, out, err = common(device)
        self.assertEqual(code, 2)
        self.assertIn(ANDROID_5, err)

    def test_tested_android_false_on_sdk_24(self):
        device = phone(sdk=24)
        with sim.simulated(device, backup=False):
            code, out, err = common(device)
        self.assertEqual(code, 0, err)
        self.assertFalse(json.loads(out)["tested_android"])

    def test_human_output_spanish_labels(self):
        device = phone()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "common", "--lang", "es")
            code_en, out_en, _ = sim.run_cli(device, "common")
        self.assertEqual(code, 0, err)
        self.assertIn("Nombre:", out)
        self.assertIn("Qué deja de funcionar:", out)
        self.assertIn("NAME:", out_en)
        self.assertNotIn("Nombre:", out_en)


if __name__ == "__main__":
    unittest.main()
