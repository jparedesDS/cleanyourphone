"""`ads` and `ads open` on the fake ADB transport."""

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
import test_simulation as sim  # noqa: E402

MSA = "com.miui.msa.global"
ANALYTICS = "com.miui.analytics"
VIDEO = "com.miui.videoplayer"
MIPICKS = "com.xiaomi.mipicks"
CLOCK = "com.google.android.deskclock"
PROFILE = {"brand": "Xiaomi", "model": "Redmi Test", "codename": "test", "android": ["14"]}


def xiaomi(sdk=34, extra=()):
    device = sim.device_for(PROFILE, serial="XM1")
    device.props["ro.build.version.sdk"] = str(sdk)
    device.enabled.update({MSA, ANALYTICS, VIDEO, MIPICKS, *extra})
    return device


def ads(device, *args):
    return sim.run_cli(device, "ads", "--json", *args)


class AdsTests(unittest.TestCase):
    def test_rows_filtered_and_shape(self):
        device = xiaomi()
        device.enabled.discard(ANALYTICS)
        device.disabled.add(ANALYTICS)
        device.roles["SMS"] = [VIDEO]  # a role holder must not be offered
        with sim.simulated(device, backup=False):
            code, out, err = ads(device)
            self.assertEqual(code, 0, err)
            self.assertEqual(
                {r["package"]: r for r in json.loads(out)["rows"]}[MIPICKS]["action"], "disable"
            )  # Google Play is present
            device.enabled.discard("com.android.vending")
            code, out, err = ads(device)
        data = json.loads(out)
        packages = {row["package"]: row for row in data["rows"]}
        self.assertEqual(data["brand"], "xiaomi")
        self.assertTrue(data["silence_supported"])
        self.assertIn(MSA, packages)
        self.assertNotIn(ANALYTICS, packages)  # disabled
        self.assertNotIn(VIDEO, packages)  # role holder
        self.assertEqual(set(packages[MSA]), {"package", "kind", "action", "name", "what", "breaks"})
        self.assertEqual(packages[MIPICKS]["action"], "silence")  # no Play Store on this phone

    def test_kept_by_bisect_is_dropped(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            adb.save_applied(device.serial, {"packages": {}, "kept": {
                MSA: {"at": "2026-11-29T10:00:00+00:00", "reason": "found by bisect", "kind": "disabled"}}})
            code, out, err = ads(device)
        self.assertEqual(code, 0, err)
        packages = {row["package"] for row in json.loads(out)["rows"]}
        self.assertNotIn(MSA, packages)
        self.assertIn(MIPICKS, packages)

    def test_ime_and_never_are_dropped(self):
        device = xiaomi()
        device.ime = MSA
        with sim.simulated(device, backup=False):
            code, out, err = ads(device)
        self.assertNotIn(MSA, {r["package"] for r in json.loads(out)["rows"]})
        with mock.patch("profiles.never_for_phone", return_value={ANALYTICS}):
            with sim.simulated(xiaomi(), backup=False) as other:
                code, out, err = ads(other)
        self.assertNotIn(ANALYTICS, {r["package"] for r in json.loads(out)["rows"]})

    def test_alarm_app_silence_row_dropped(self):
        device = xiaomi()
        device.alarms = [VIDEO]
        with sim.simulated(device, backup=False):
            code, out, err = ads(device)
        self.assertNotIn(VIDEO, {r["package"] for r in json.loads(out)["rows"]})

    def test_old_android_still_lists_silence(self):
        device = xiaomi(sdk=32)
        with sim.simulated(device, backup=False):
            code, out, err = ads(device)
        data = json.loads(out)
        self.assertFalse(data["silence_supported"])
        self.assertEqual(data["sdk"], 32)
        self.assertEqual({r["package"]: r for r in data["rows"]}[VIDEO]["action"], "silence")

    def test_guides_only_brand_and_installed(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            code, out, err = ads(device)
        guides = json.loads(out)["guides"]
        self.assertEqual({g["brand"] for g in guides}, {"xiaomi"})
        opened = {item["package"] for g in guides for item in g["open"]}
        self.assertIn(MSA, opened)
        self.assertNotIn("com.mi.globalminusscreen", opened)  # not on this phone

    def test_spanish_and_human_output(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "ads", "--lang", "es", "--json")
            data = json.loads(out)
            code2, human, err2 = sim.run_cli(device, "ads")
            code3, human_es, _ = sim.run_cli(device, "ads", "--lang", "es")
        row = next(r for r in data["rows"] if r["package"] == MSA)
        self.assertIn(row["what"], human_es)
        self.assertEqual(code2, 0)
        self.assertIn(MSA, human)
        self.assertIn("ACTION", human)
        self.assertIn("WHAT BREAKS", human)
        self.assertIn("1.", human)

    def test_role_holders_unreadable_refuses(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            with mock.patch.object(adb, "role_holders", side_effect=adb.AdbError("nope")):
                code, out, err = ads(device)
        self.assertEqual(code, 2)
        self.assertIn("role holders", err)

    def test_invalid_catalog_exits_2(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            with mock.patch("catalog.validate_ads", return_value=["boom"]):
                code, out, err = ads(device)
        self.assertEqual(code, 2)
        self.assertIn("boom", err)


class AdsOpenTests(unittest.TestCase):
    def test_open_app_details(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "ads", "open", MSA)
        self.assertEqual(code, 0, err)
        self.assertEqual(
            device.started,
            [f"am start -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:{MSA}"],
        )

    def test_open_notifications(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "ads", "open", MSA, "--notifications")
        self.assertEqual(code, 0, err)
        self.assertEqual(
            device.started,
            [f"am start -a android.settings.APP_NOTIFICATION_SETTINGS --es android.provider.extra.APP_PACKAGE {MSA}"],
        )

    def test_invalid_package_no_adb_call(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            with mock.patch.object(adb, "adb_run") as spy:
                with self.assertRaises(SystemExit) as caught:
                    import phone
                    phone.main(["--serial", "XM1", "ads", "open", "bad pkg;rm"])
        self.assertEqual(caught.exception.code, 2)
        spy.assert_not_called()

    def test_not_installed_exits_2(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "ads", "open", "com.not.here")
        self.assertEqual(code, 2)
        self.assertEqual(device.started, [])


class SpanishLabelTests(unittest.TestCase):
    def test_spanish_human_output_has_accented_labels(self):
        device = xiaomi()
        with sim.simulated(device, backup=False):
            code, human, _ = sim.run_cli(device, "ads")
            code_es, human_es, err = sim.run_cli(device, "ads", "--lang", "es")
        self.assertEqual(code_es, 0, err)
        self.assertNotEqual(human, human_es)
        for label in ("Nombre: ", "  Acción: ", "  Qué es: ", "  Qué deja de funcionar: "):
            self.assertIn(label, human_es)
        for label in ("NAME:", "ACTION:", "WHAT IT IS:", "WHAT BREAKS:", "Accion", "Que es", "Que se rompe"):
            self.assertNotIn(label, human_es)
        self.assertIn("desactivar", human_es)

    def test_spanish_empty_message_has_accents(self):
        device = xiaomi()
        device.enabled.difference_update({MSA, ANALYTICS, VIDEO, MIPICKS})
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "ads", "--lang", "es")
        self.assertEqual(code, 0, err)
        self.assertIn("No hay fuentes de anuncios conocidas en este móvil.", out)


if __name__ == "__main__":
    unittest.main()
