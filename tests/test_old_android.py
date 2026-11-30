"""Android 6-7 (SDK 23-25) may change packages over USB; Android 5 (SDK 21-22) is read-only.

The legacy role reads replay transcripts in tests/fixtures/aosp_api23..25. Their output shapes
are derived from AOSP sources; tests/fixtures/aosp_api2x/README.md cites the file and tag of each.
These are not device tests.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import adb  # noqa: E402
import checks  # noqa: E402
import profiles  # noqa: E402
import reboot  # noqa: E402
import test_reboot  # noqa: E402
import test_simulation as sim  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
ANDROID_5 = "Android 5: CleanYourPhone can only show a report on this phone; it cannot turn apps off without root."
LABEL_6_7 = "Android 6–7: not yet tested on a real phone"
BLOAT = "com.example.bloat"
FEEDBACK = "com.google.android.feedback"  # a catalog `any` / low entry, so `common` lists it
IME = "com.android.inputmethod.latin"
SMS = "com.android.messaging"
EXPECTED = {
    23: {"DIALER": ["com.android.dialer"], "SMS": [SMS], "HOME": ["com.android.launcher3"]},
    24: {"DIALER": ["com.android.dialer"], "SMS": [SMS], "HOME": ["com.android.launcher3"]},
    25: {
        "DIALER": ["com.google.android.dialer"],
        "SMS": [SMS],
        "HOME": ["com.google.android.apps.nexuslauncher"],
    },
}
EXPECTED[26] = EXPECTED[28] = EXPECTED[29] = EXPECTED[25]
RELEASE = {19: "4.4.4", 21: "5.0.2", 22: "5.1.1", 23: "6.0.1", 24: "7.0", 25: "7.1.2", 26: "8.0.0",
           28: "9", 29: "10"}


def fixture(sdk: int, name: str) -> str:
    # The newest transcript folder at or below this SDK (SDK 29 replays SDK 28: no role service).
    level = next((n for n in (28, 26, 25, 24, 23) if n <= sdk), 23)
    folder = f"aosp_api{level}"
    return (FIXTURES / folder / name).read_text(encoding="utf-8")


class LegacyPhone(sim.FakeDevice):
    """A phone on SDK 21-25: no `cmd role`; SDK 23 and older have no `cmd` at all.

    `files` overrides a fixture name, e.g. {"preferred": "dumpsys_package_preferred_no_home.out"}.
    """

    def __init__(self, sdk: int, serial: str = "OLD1", files=None):
        roles = EXPECTED.get(sdk, EXPECTED[23])
        packages = set(sim.CORE) | {"com.android.phone", BLOAT, FEEDBACK, IME}
        packages |= {pkg for values in roles.values() for pkg in values}
        packages |= {"com.android.launcher3", "com.example.otherhome"}
        props = {
            "ro.product.brand": "Motorola",
            "ro.product.manufacturer": "motorola",
            "ro.product.model": "Moto Test",
            "ro.product.device": "oldtest",
            "ro.product.name": "oldtest",
            "ro.build.version.release": RELEASE.get(sdk, "6.0.1"),
            "ro.build.version.sdk": str(sdk),
            "ro.build.version.security_patch": "2017-10-01",
            "ro.build.fingerprint": f"motorola/oldtest/oldtest:{RELEASE.get(sdk, '6.0.1')}/OLD/1:user/release-keys",
            "ro.build.display.id": "OLD",
            "ro.build.characteristics": "default",
            "ro.boot.verifiedbootstate": "green",
            "ro.boot.flash.locked": "1",
            "ro.debuggable": "0",
            "ro.serialno": serial,
        }
        super().__init__(serial, props, packages, roles={}, ime=IME)
        self.sdk = sdk
        self.files = {
            "dialer": "telecom_get-default-dialer.out",
            "sms": "settings_secure_sms_default_application.out",
            "ime": "settings_secure_default_input_method.out",
            "preferred": "dumpsys_package_preferred.out",
            "policy": "dumpsys_device_policy.out",
            "resolve_home": "resolve-activity_home.out",
            **(files or {}),
        }
        self.commands = []

    def out(self, name: str):
        return self.result(out=fixture(self.sdk, self.files[name]))

    def shell(self, command):
        self.commands.append(command)
        old = self.sdk <= 23
        if command.startswith("cmd "):
            if old:  # adb shell v1 (no shell_v2 before Android 7): stderr merged, exit 0
                return self.result(out=fixture(23, "cmd.out"))
            if command.startswith("cmd role "):
                return self.result(20, err=fixture(self.sdk, "cmd_role.err"))
            if "android.intent.category.HOME" in command and "resolve-activity" in command:
                return self.out("resolve_home")
            if "android.intent.category.HOME" in command and "query-activities" in command:
                return self.result(out=fixture(self.sdk, "query-activities_home.out"))
        if command == "telecom get-default-dialer":
            if self.sdk < 23:
                return self.result(out="/system/bin/sh: telecom: not found\n")
            return self.out("dialer")
        if command == "settings get secure dialer_default_application":
            return self.result(out="null\n")
        if command == "settings get secure sms_default_application":
            return self.out("sms")
        if command == "settings get secure default_input_method":
            return self.out("ime")
        if command == "dumpsys package preferred":
            return self.out("preferred")
        if command == "dumpsys device_policy":
            return self.out("policy")
        return super().shell(command)


def run(device, *args):
    with sim.simulated(device):
        return sim.run_cli(device, *args)


def pm_writes(device):
    return [c for c in device.commands if c.startswith(("pm disable", "pm enable", "pm revoke", "pm grant"))]


class LegacyRoleTests(unittest.TestCase):
    def test_sdk_23_24_25_may_disable_with_roles_read_legacy(self):
        self.check_legacy_writes(23, 24, 25)

    def test_sdk_26_28_may_disable_with_roles_read_legacy(self):
        """Android 8-9 have `cmd` but no role service: the same cited legacy reads apply."""
        self.check_legacy_writes(26, 28)

    def test_sdk_29_role_service_unavailable_refuses(self):
        """Android 10+ has the role service; `Can't find service: role` there is a failed read."""
        device = LegacyPhone(29)
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "disable", BLOAT)
            self.assertEqual(code, 2, out)
            self.assertIn("role service is unavailable", err)
            code, out, err = sim.run_cli(device, "common", "--json")
            self.assertEqual(code, 2, out)
            self.assertIn("Refusing to suggest changes", err)
            found = {c["check"]: c for c in checks.verify_checks(device.serial, read_only=True)}
        self.assertEqual(found["Role holders"]["status"], "FAIL")
        self.assertNotIn(BLOAT, device.disabled)
        self.assertEqual(pm_writes(device), [])
        self.assertFalse([c for c in device.commands if c.startswith(("telecom ", "dumpsys package preferred"))],
                         "no legacy read may stand in for the role service on Android 10+")

    def check_legacy_writes(self, *levels):
        for sdk in levels:
            with self.subTest(sdk=sdk):
                device = LegacyPhone(sdk)
                with sim.simulated(device):
                    code, out, err = sim.run_cli(device, "--json", "roles")
                    self.assertEqual(code, 0, err)
                    data = json.loads(out)
                    self.assertFalse(data["roles_supported"])
                    for role, values in EXPECTED[sdk].items():
                        self.assertEqual(data["roles"].get(role), values, role)
                    code, out, err = sim.run_cli(device, "disable", BLOAT)
                    self.assertEqual(code, 0, out + err)
                    self.assertIn(BLOAT, device.disabled)
                    home = EXPECTED[sdk]["HOME"][0]
                    code, out, err = sim.run_cli(device, "disable", home)
                    self.assertEqual(code, 2)
                    self.assertIn("HOME", err)
                    self.assertNotIn(home, device.disabled)
                if sdk == 23:
                    self.assertIn("dumpsys package preferred", device.commands)
                    self.assertFalse([c for c in device.commands if c.startswith("cmd package resolve-activity")],
                                     "SDK 23 has no `cmd`; HOME must come from a command that exists there")

    def test_sdk_23_unreadable_home_refuses_writes_and_common(self):
        """Review Focus 3: no `cmd` and no preferred HOME means HOME is unknown: refuse, never assume."""
        cases = {
            "HOME none chosen": {"preferred": "dumpsys_package_preferred_no_home.out"},
            "HOME other user only": {"preferred": "dumpsys_package_preferred_other_user.out"},
            "HOME not always": {"preferred": "dumpsys_package_preferred_not_always.out"},
            "DIALER null": {"dialer": "telecom_get-default-dialer_null.out"},
            "SMS null": {"sms": "settings_secure_null.out"},
            "keyboard null": {"ime": "settings_secure_null.out"},
        }
        for label, files in cases.items():
            with self.subTest(label):
                device = LegacyPhone(23, files=files)
                with sim.simulated(device):
                    code, out, err = sim.run_cli(device, "disable", BLOAT)
                    self.assertEqual(code, 2, out)
                    self.assertIn("Refusing", err)
                    self.assertNotIn(BLOAT, device.disabled)
                    self.assertEqual(pm_writes(device), [])
                    code, out, err = sim.run_cli(device, "common", "--json")
                    self.assertEqual(code, 2, out)
                    self.assertIn("Refusing to suggest changes", err)
                    self.assertEqual(out, "")
                    code, out, err = sim.run_cli(device, "ads", "--json")
                    self.assertEqual(code, 2, out)
                    self.assertIn("Refusing to suggest changes", err)
                    found = {c["check"]: c for c in checks.verify_checks(device.serial)}
                    self.assertTrue(checks.has_failures(list(found.values())))

    def test_sdk_25_home_chooser_is_not_a_home_app(self):
        """Two launchers and no default: `resolve-activity` answers the chooser, not a Home app."""
        device = LegacyPhone(25, files={"resolve_home": "resolve-activity_home_chooser.out"})
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "disable", BLOAT)
            self.assertEqual(code, 2)
            self.assertIn("HOME", err)
            code, out, err = sim.run_cli(device, "common", "--json")
            self.assertEqual(code, 2)
        self.assertNotIn(BLOAT, device.disabled)

    def test_preferred_home_parser(self):
        self.assertEqual(adb.parse_preferred_home(fixture(23, "dumpsys_package_preferred.out")), "com.android.launcher3")
        for name in ("dumpsys_package_preferred_no_home.out", "dumpsys_package_preferred_other_user.out",
                     "dumpsys_package_preferred_not_always.out"):
            with self.subTest(name):
                self.assertIsNone(adb.parse_preferred_home(fixture(23, name)))
        two = fixture(23, "dumpsys_package_preferred.out") + (
            "        aa11bb2 com.example.otherhome/.Home\n"
            "         mMatch=0x100000 mAlways=true\n"
            "          Action: \"android.intent.action.MAIN\"\n"
            "          Category: \"android.intent.category.HOME\"\n"
        )
        self.assertIsNone(adb.parse_preferred_home(two))
        self.assertIsNone(adb.parse_preferred_home(""))
        self.assertIsNone(adb.parse_preferred_home("/system/bin/sh: dumpsys: not found"))

    def test_telecom_null_is_unknown_even_with_a_setting(self):
        """`telecom get-default-dialer` = null is TelecomManager's own answer: no stale setting wins."""
        answers = {"telecom get-default-dialer": "null\n",
                   "settings get secure dialer_default_application": "com.old.dialer\n"}
        with mock.patch.object(adb, "_shell_or_empty", side_effect=lambda c, s: answers.get(c, "")):
            self.assertIsNone(adb.legacy_dialer_package("S", 23))
            self.assertIsNone(adb.legacy_dialer_package("S", 25))

    def test_only_a_missing_role_service_falls_back(self):
        import subprocess
        missing = subprocess.CompletedProcess([], 20, "", "Can't find service: role\n")
        other = subprocess.CompletedProcess([], 20, "", "Can't find service: package\n")
        with mock.patch.object(adb, "adb_run", return_value=missing), \
                mock.patch.object(adb, "_shell_or_empty", return_value=""):
            holders, supported = adb.role_holders("S", sdk=25)
        self.assertFalse(supported)
        self.assertEqual(adb.missing_roles(holders, True), ["DIALER", "SMS", "HOME"])
        with mock.patch.object(adb, "adb_run", return_value=other):
            with self.assertRaises(adb.AdbError):
                adb.role_holders("S", sdk=25)

    def test_resolved_activity_must_be_listed(self):
        answers = {
            "resolve": "priority=0 preferredOrder=0\ncom.oem.resolver/.Chooser\n",
            "query": "2 activities found:\n  Activity #0:\n    priority=0\n    com.a.home/.Main\n"
                     "  Activity #1:\n    priority=0\n    com.b.home/.Main\n",
        }
        fake = lambda c, s: answers["resolve"] if "resolve-activity" in c else answers["query"]  # noqa: E731
        with mock.patch.object(adb, "_shell_or_empty", side_effect=fake):
            self.assertIsNone(adb.default_home_package("S", 24))
        answers["resolve"] = "priority=0\ncom.b.home/.Main\n"
        with mock.patch.object(adb, "_shell_or_empty", side_effect=fake):
            self.assertEqual(adb.default_home_package("S", 24), "com.b.home")

    def test_sdk_23_profile_owner_is_managed(self):
        """Android 6 prints `Profile Owner (User 0):`; it must count as managed."""
        device = LegacyPhone(23, files={"policy": "dumpsys_device_policy_profile_owner.out"})
        code, out, err = run(device, "disable", BLOAT)
        self.assertEqual(code, 2)
        self.assertIn("device/profile owner", err)
        self.assertEqual(pm_writes(device), [])


class Android5Tests(unittest.TestCase):
    def write_commands(self, selection: str):
        return {
            "disable": ["disable", BLOAT],
            "enable": ["enable", BLOAT],
            "apply": ["apply", "--profile", "google-pixel-8", "--yes"],
            "silence": ["silence", BLOAT],
            "restore": ["restore"],
            "reapply": ["reapply", "--yes"],
            # `import` never applies (there is no `--apply`); it prints commands to apply, so it
            # refuses on a phone that cannot run them.
            "import": ["import", selection],
            "bisect start": ["bisect", "start"],
        }

    def test_sdk_22_refuses_every_write_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            selection = Path(tmp) / "selection.json"
            selection.write_text(json.dumps({"format": "cleanyourphone-selection/1", "packages": [{"package": BLOAT, "why": "test"}]}), encoding="utf-8")
            for sdk in (22, 21, 19):
                for name, args in self.write_commands(str(selection)).items():
                    with self.subTest(sdk=sdk, command=name):
                        device = LegacyPhone(sdk)
                        with sim.simulated(device):
                            adb.save_applied(device.serial, {"packages": {BLOAT: {"at": "x", "why": "t"}}})
                            code, out, err = sim.run_cli(device, *args)
                        self.assertEqual(code, 2, out + err)
                        if sdk >= 21:
                            self.assertIn(ANDROID_5, err)
                        else:
                            self.assertIn("older than Android 5", err)
                        self.assertEqual(pm_writes(device), [])

    def test_sdk_22_read_commands_still_work(self):
        for args in (["doctor"], ["probe"], ["list"], ["report"]):
            with self.subTest(command=args[0]):
                device = LegacyPhone(22)
                code, out, err = run(device, *args)
                self.assertEqual(code, 0, out + err)
                self.assertNotIn(ANDROID_5, err)
                self.assertEqual(pm_writes(device), [])

    def test_sdk_22_report_is_honest(self):
        """A healthy Android 5 phone: roles it cannot read are WARN, and there is nothing to undo."""
        device = LegacyPhone(22)
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "--json", "report")
            data = json.loads(out[out.index("{"):])
            text = Path(data["path"]).read_text(encoding="utf-8")
        self.assertEqual(code, 0, out + err)
        found = {c["check"]: c for c in data["checks"]}
        self.assertEqual(found["Android"]["status"], "FAIL")
        self.assertIn("read-only", found["Android"]["detail"])
        self.assertEqual(found["Dialer"], {"check": "Dialer", "status": "WARN", "detail": "cannot read on Android 5.1.1"})
        self.assertEqual(found["SMS"]["status"], "PASS")
        self.assertNotIn("no enabled", text)
        undo = text[text.index("## Undo"):]
        self.assertNotIn("restore", undo)
        self.assertIn("Nothing to undo", undo)

    def test_single_launcher_android_6_verify_warns_but_writes_refuse(self):
        device = LegacyPhone(23, files={"preferred": "dumpsys_package_preferred_no_home.out"})
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "--json", "verify")
            found = {c["check"]: c for c in json.loads(out)}
            self.assertEqual(code, 0, out + err)
            self.assertEqual(found["Home"], {"check": "Home", "status": "WARN", "detail": "cannot read on Android 6.0.1"})
            # After a change the same unreadable role is a FAIL (batches roll back on it).
            strict = {c["check"]: c for c in checks.verify_checks(device.serial)}
            self.assertEqual(strict["Home"]["status"], "FAIL")
            code, out, err = sim.run_cli(device, "disable", BLOAT)
            self.assertEqual(code, 2)
        self.assertEqual(pm_writes(device), [])

    def test_unknown_sdk_refuses_writes(self):
        device = LegacyPhone(23)
        device.props["ro.build.version.sdk"] = ""
        code, out, err = run(device, "disable", BLOAT)
        self.assertEqual(code, 2)
        self.assertIn("Android version", err)
        self.assertEqual(pm_writes(device), [])

    def test_common_unknown_sdk_is_not_called_android_5(self):
        device = LegacyPhone(23)
        device.props["ro.build.version.sdk"] = ""
        code, out, err = run(device, "common", "--json")
        self.assertEqual(code, 2)
        self.assertIn("Android version", err)
        self.assertNotIn(ANDROID_5, err)


class LabelTests(unittest.TestCase):
    def test_verify_android_line_per_sdk(self):
        for sdk, status, text in ((26, "PASS", None), (25, "WARN", LABEL_6_7), (24, "WARN", LABEL_6_7),
                                  (23, "WARN", LABEL_6_7), (22, "FAIL", "read-only"), (21, "FAIL", "read-only")):
            with self.subTest(sdk=sdk):
                device = LegacyPhone(sdk)
                with sim.simulated(device):
                    found = {c["check"]: c for c in checks.verify_checks(device.serial)}
                self.assertEqual(found["Android"]["status"], status)
                if text:
                    self.assertIn(text, found["Android"]["detail"])

    def test_doctor_shows_untested_label_on_sdk_24(self):
        device = LegacyPhone(24)
        code, out, err = run(device, "doctor")
        self.assertEqual(code, 0, err)
        self.assertIn(LABEL_6_7, out)
        self.assertIn("use a USB cable", out)
        self.assertNotIn("older than 8", out)

    def test_common_lists_with_untested_label_on_sdk_24(self):
        device = LegacyPhone(24)
        code, out, err = run(device, "common")
        self.assertEqual(code, 0, err)
        self.assertIn(LABEL_6_7, out)
        self.assertIn(FEEDBACK, out)
        code, out, err = run(LegacyPhone(24), "common", "--lang", "es")
        self.assertEqual(code, 0, err)
        self.assertIn("Android 6–7: aún no probado en un móvil real", out)

    def test_plan_shows_untested_label_on_sdk_23_25(self):
        for sdk, tested in ((23, False), (24, False), (25, False), (26, True)):
            with self.subTest(sdk=sdk):
                code, out, err = run(LegacyPhone(sdk), "plan", "--profile", "generic-android")
                self.assertEqual(code, 0, out + err)
                self.assertEqual(LABEL_6_7 in out, not tested)
                code, out, err = run(LegacyPhone(sdk), "--json", "plan", "--profile", "generic-android")
                self.assertEqual(code, 0, out + err)
                self.assertIs(json.loads(out)["tested_android"], tested)

    def test_doctor_usb_hint_only_below_android_11(self):
        for sdk, expected in ((29, True), (30, False)):
            with self.subTest(sdk=sdk):
                device = sim.device_for(profiles.load_profile("google-pixel-8"), serial="P1")
                device.props["ro.build.version.sdk"] = str(sdk)
                code, out, err = run(device, "doctor")
                self.assertEqual(code, 0, err)
                self.assertEqual("use a USB cable" in out, expected)
                self.assertNotIn(LABEL_6_7, out)


class DifferentPhoneTests(unittest.TestCase):
    def test_reboot_wait_reports_different_phone(self):
        clock = test_reboot.Clock()
        device = test_reboot.pixel()
        phone_ = test_reboot.RebootingPhone(device, clock)
        original = phone_.run

        def swap(args, serial=None, timeout=120):
            if phone_.rebooted_at is not None:
                device.props["ro.serialno"] = "ANOTHER-PHONE-9"
            return original(args, serial=serial, timeout=timeout)

        phone_.run = swap
        with sim.simulated(device):
            code, out, err = test_reboot.run(phone_, clock, "--json", "reboot", "--wait")
        self.assertEqual(code, 2, out + err)
        data = json.loads(out[out.index("{"):])
        self.assertEqual(data["status"], "different_phone")
        self.assertEqual(data["message"], "This is not the same phone. Connect the phone you were cleaning.")
        self.assertEqual(data["checks"], [])

    def test_reboot_same_phone_still_ok(self):
        clock = test_reboot.Clock()
        device = test_reboot.pixel()
        with sim.simulated(device):
            phone_ = test_reboot.RebootingPhone(device, clock)
            code, out, err = test_reboot.run(phone_, clock, "--json", "reboot", "--wait")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads(out[out.index("{"):])["status"], "ok")


if __name__ == "__main__":
    unittest.main()
