"""Role reads across Android versions: `cmd role` without `get-role-holders` (Android 10-13) and
Android 16 (SDK 36).

`tests/fixtures/oneplus_api30/` holds read-only output from a OnePlus 6T on Android 11;
`tests/fixtures/aosp_api36/` is written in the shape of AOSP main. Each folder's README cites its
source. These replay transcripts against the real CLI; they are not device tests.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import adb  # noqa: E402
import checks  # noqa: E402
import test_simulation as sim  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
FEEDBACK = "com.google.android.feedback"  # a catalog `any` / low entry, so `common` lists it
GBOARD = "com.google.android.inputmethod.latin"
ONEPLUS = {"DIALER": ["com.oneplus.dialer"], "SMS": ["com.oneplus.mms"], "HOME": ["net.oneplus.launcher"]}
PIXEL = {
    "DIALER": ["com.google.android.dialer"],
    "SMS": ["com.google.android.apps.messaging"],
    "HOME": ["com.google.android.apps.nexuslauncher"],
    "ASSISTANT": [],
    "EMERGENCY": ["com.android.emergency"],
}
ONEPLUS_DUMP = {**ONEPLUS, "ASSISTANT": ["com.google.android.googlequicksearchbox"],
                "EMERGENCY": ["com.android.emergency"]}
RELEASE = {29: "10", 30: "11", 33: "13", 34: "14", 36: "16"}
HOME_INTENT = "-a android.intent.action.MAIN -c android.intent.category.HOME"
SMS_INTENT = "-a android.intent.action.SENDTO -c android.intent.category.DEFAULT -d sms:"
DIAL_INTENT = "-a android.intent.action.DIAL -c android.intent.category.DEFAULT"


def read(folder: str, name: str) -> str:
    return (FIXTURES / folder / name).read_text(encoding="utf-8")


def props(brand: str, sdk: int, serial: str) -> dict:
    release = RELEASE[sdk]
    codename = f"{brand.lower()}test"
    return {
        "ro.product.brand": brand,
        "ro.product.manufacturer": brand,
        "ro.product.model": f"{brand} Test",
        "ro.product.device": codename,
        "ro.product.name": codename,
        "ro.build.version.release": release,
        "ro.build.version.sdk": str(sdk),
        "ro.build.version.security_patch": "2026-10-01",
        "ro.build.fingerprint": f"{brand}/{codename}/{codename}:{release}/TEST/1:user/release-keys",
        "ro.build.display.id": "TEST",
        "ro.build.characteristics": "phone",
        "ro.boot.verifiedbootstate": "green",
        "ro.boot.flash.locked": "1",
        "ro.debuggable": "0",
        "ro.serialno": serial,
    }


class NoGetRoleHoldersPhone(sim.FakeDevice):
    """A OnePlus whose role service answers `Unknown command: get-role-holders` (Android 10-13)."""

    def __init__(self, sdk: int, serial: str = "OP6T1", dumpsys_role="dumpsys_role.out", sms_resolves=True):
        packages = set(sim.CORE) | {"com.android.phone", FEEDBACK, GBOARD}
        packages |= {pkg for values in ONEPLUS_DUMP.values() for pkg in values}
        super().__init__(serial, props("OnePlus", sdk, serial), packages, roles={}, ime=GBOARD)
        self.commands = []
        # A fixture name, raw text, or None (the dump cannot be read: empty output).
        self.dumpsys_role = dumpsys_role
        # False: the SMS intent resolves to nothing, as before the first unlock after a reboot.
        self.sms_resolves = sms_resolves

    def replay(self, name: str, code: int = 0):
        return self.result(code, out=read("oneplus_api30", name))

    def shell(self, command):
        self.commands.append(command)
        if command.startswith("cmd role "):
            return self.replay("cmd_role_get-role-holders.out", 255)
        if command == "dumpsys role":
            if self.dumpsys_role is None:
                return self.result(out="")
            if self.dumpsys_role.endswith(".out"):
                return self.replay(self.dumpsys_role)
            return self.result(out=self.dumpsys_role)
        if not self.sms_resolves and SMS_INTENT in command:
            return self.result(out="No activity found\n")
        if command == "telecom get-default-dialer":
            return self.replay("telecom_get-default-dialer.out")
        if command in ("settings get secure dialer_default_application",
                       "settings get secure sms_default_application"):
            return self.replay("settings_secure_null.out")
        if command == "settings get secure default_input_method":
            return self.replay("settings_secure_default_input_method.out")
        for intent, suffix in ((HOME_INTENT, "home"), (SMS_INTENT, "sms"), (DIAL_INTENT, "dial")):
            if command == f"cmd package resolve-activity --brief {intent}":
                return self.replay(f"resolve-activity_{suffix}.out")
            if command == f"cmd package query-activities --brief {intent}" and suffix != "dial":
                return self.replay(f"query-activities_{suffix}.out")
        return super().shell(command)


class Android16Phone(sim.FakeDevice):
    """A Pixel on SDK 36 replaying `get-role-holders` and `query-activities` in the AOSP main shape."""

    def __init__(self, serial: str = "PIXEL16"):
        packages = set(sim.CORE) | {"com.android.phone", FEEDBACK, GBOARD}
        packages |= {pkg for values in PIXEL.values() for pkg in values}
        super().__init__(serial, props("Google", 36, serial), packages, roles={}, ime=GBOARD)

    def shell(self, command):
        if command.startswith("cmd role get-role-holders android.app.role."):
            return self.result(out=read("aosp_api36", f"cmd_role_{command.rsplit('.', 1)[-1]}.out"))
        if command == "settings get secure default_input_method":
            return self.result(out=read("aosp_api36", "settings_secure_default_input_method.out"))
        if command == f"cmd package query-activities --brief {HOME_INTENT}":
            return self.result(out=read("aosp_api36", "query-activities_home.out"))
        return super().shell(command)


class NoGetRoleHoldersTests(unittest.TestCase):
    def test_sdk_29_30_33_read_dumpsys_role(self):
        """The role service's own dump wins, even when the SMS intent resolves to nothing."""
        for sdk in (29, 30, 33):
            with self.subTest(sdk=sdk):
                device = NoGetRoleHoldersPhone(sdk, sms_resolves=False)
                with sim.simulated(device):
                    code, out, err = sim.run_cli(device, "--json", "roles")
                    self.assertEqual(code, 0, err)
                    data = json.loads(out)
                    self.assertFalse(data["roles_supported"])
                    self.assertEqual(data["roles"], ONEPLUS_DUMP)
                    found = {c["check"]: c for c in checks.verify_checks(device.serial, read_only=True)}
                    self.assertEqual(found["SMS"]["status"], "PASS", found["SMS"])
                    code, out, err = sim.run_cli(device, "disable", "com.oneplus.mms")
                    self.assertEqual(code, 2)
                    self.assertIn("SMS", err)
                self.assertNotIn("com.oneplus.mms", device.disabled)
                self.assertFalse([c for c in device.commands if c.startswith("telecom ")])

    def test_dumpsys_role_is_labelled_as_what_was_read(self):
        device = NoGetRoleHoldersPhone(30, sms_resolves=False)
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "roles")
            self.assertEqual(code, 0, err)
            self.assertIn("read from `dumpsys role`", out)
            self.assertNotIn("unavailable", out)
            code, out, err = sim.run_cli(device, "plan", "--profile", "generic-android")
            self.assertEqual(code, 0, err)
            self.assertIn("role holders were read from `dumpsys role`", err + out)
            self.assertNotIn("is unavailable on this Android", err + out)

    def test_unparseable_dumpsys_role_falls_back_to_legacy_reads(self):
        dumps = (None, "Permission Denial: can't dump role\n", read("oneplus_api30", "dumpsys_role.out")[:-3])
        for dump in dumps:
            with self.subTest(dump=(dump or "")[:30]):
                device = NoGetRoleHoldersPhone(30, dumpsys_role=dump, sms_resolves=False)
                with sim.simulated(device):
                    code, out, err = sim.run_cli(device, "--json", "roles")
                    self.assertEqual(code, 0, err)
                    self.assertEqual(json.loads(out)["roles"], {k: ONEPLUS[k] for k in ("DIALER", "HOME")})
                    code, out, err = sim.run_cli(device, "disable", FEEDBACK)
                    self.assertEqual(code, 2, out)
                    self.assertIn("SMS", err)
                self.assertNotIn(FEEDBACK, device.disabled)

    def test_sdk_29_30_33_use_legacy_reads(self):
        """Without a readable `dumpsys role`, the legacy reads stand in."""
        for sdk in (29, 30, 33):
            with self.subTest(sdk=sdk):
                device = NoGetRoleHoldersPhone(sdk, dumpsys_role=None)
                with sim.simulated(device):
                    code, out, err = sim.run_cli(device, "--json", "roles")
                    self.assertEqual(code, 0, err)
                    data = json.loads(out)
                    self.assertFalse(data["roles_supported"])
                    self.assertEqual(data["roles"], ONEPLUS)
                    self.assertEqual(data["ime"], GBOARD)
                    self.assertEqual(data["home_activities"],
                                     ["com.android.settings/.FallbackHome", "net.oneplus.launcher/.Launcher"])
                    code, out, err = sim.run_cli(device, "roles")
                    self.assertEqual(code, 0, err)
                    self.assertNotIn("data/user", out)
                    self.assertIn("read from the older Android commands", out)
                    code, out, err = sim.run_cli(device, "plan", "--profile", "generic-android")
                    self.assertEqual(code, 0, err)
                    code, out, err = sim.run_cli(device, "common", "--json")
                    self.assertEqual(code, 0, err)
                    self.assertIn(FEEDBACK, [row["package"] for row in json.loads(out)["rows"]])
                    code, out, err = sim.run_cli(device, "ads", "--json")
                    self.assertEqual(code, 0, err)
                    found = {c["check"]: c for c in checks.verify_checks(device.serial, read_only=True)}
                    for check in ("Dialer", "SMS", "Home", "Keyboard"):
                        self.assertEqual(found[check]["status"], "PASS", found[check])
                    code, out, err = sim.run_cli(device, "disable", "com.oneplus.dialer")
                    self.assertEqual(code, 2)
                    self.assertIn("DIALER", err)
                    self.assertNotIn("com.oneplus.dialer", device.disabled)
                    code, out, err = sim.run_cli(device, "disable", FEEDBACK)
                    self.assertEqual(code, 0, out + err)
                    self.assertIn(FEEDBACK, device.disabled)

    def test_sdk_34_and_36_unknown_subcommand_refuses(self):
        """Android 14 added `get-role-holders`: from there "Unknown command" is a failed read."""
        for sdk in (34, 36):
            with self.subTest(sdk=sdk):
                device = NoGetRoleHoldersPhone(sdk)
                with sim.simulated(device):
                    code, out, err = sim.run_cli(device, "disable", FEEDBACK)
                    self.assertEqual(code, 2, out)
                    self.assertIn("role service is unavailable", err)
                    code, out, err = sim.run_cli(device, "common", "--json")
                    self.assertEqual(code, 2, out)
                    self.assertIn("Refusing to suggest changes", err)
                    code, out, err = sim.run_cli(device, "plan", "--profile", "generic-android")
                    self.assertEqual(code, 2, out)
                self.assertNotIn(FEEDBACK, device.disabled)
                self.assertFalse([c for c in device.commands if c.startswith("telecom ")],
                                 "no legacy read may stand in once `get-role-holders` exists")

    def test_unknown_sdk_refuses(self):
        unknown = subprocess.CompletedProcess([], 255, "Unknown command: get-role-holders\n", "")
        with mock.patch.object(adb, "adb_run", return_value=unknown), \
                mock.patch.object(adb, "getprop", return_value=""):
            with self.assertRaises(adb.AdbError):
                adb.role_holders("S")

    def test_missing_role_service_still_refuses_on_sdk_29_33(self):
        missing = subprocess.CompletedProcess([], 20, "", "cmd: Can't find service: role\n")
        for sdk in (29, 30, 33):
            with self.subTest(sdk=sdk), mock.patch.object(adb, "adb_run", return_value=missing):
                with self.assertRaises(adb.AdbError):
                    adb.role_holders("S", sdk=sdk)


def role_block(name: str, *holders: str) -> str:
    lines = ["      {", f"        name={name}"]
    if len(holders) == 1:
        lines.append(f"        holders={holders[0]}")
    elif holders:
        lines += ["        holders=["] + [f"          {h}" for h in holders] + ["        ]"]
    return "\n".join(lines + ["      }"]) + "\n"


def user_state(user: int, roles: str, named: bool) -> str:
    """One `RoleUserState.dump`: `user_states={` alone, or an unnamed `{` inside `user_states=[`."""
    head, tail = ("  user_states={\n", "  }\n") if named else ("    {\n", "    }\n")
    return head + f"    user_id={user}\n    version=1\n    packages_hash=00\n    roles=[\n" + roles + "    ]\n" + tail


class DumpsysRoleParserTests(unittest.TestCase):
    SMS = role_block("android.app.role.SMS", "com.oneplus.mms")

    def test_device_fixture(self):
        parsed = adb.parse_dumpsys_role(read("oneplus_api30", "dumpsys_role.out"))
        self.assertEqual(parsed["android.app.role.SMS"], ["com.oneplus.mms"])
        self.assertEqual(parsed["android.app.role.DIALER"], ["com.oneplus.dialer"])
        self.assertEqual(parsed["android.app.role.HOME"], ["net.oneplus.launcher"])
        self.assertEqual(parsed["android.app.role.CALL_SCREENING"], [])

    def test_multi_user_takes_user_0_only(self):
        other = role_block("android.app.role.SMS", "com.android.messaging")
        text = ("ROLE STATE (dumpsys role):\n{\n  user_states=[\n" + user_state(10, other, False)
                + user_state(0, self.SMS, False) + "  ]\n}\n")
        self.assertEqual(adb.parse_dumpsys_role(text), {"android.app.role.SMS": ["com.oneplus.mms"]})

    def test_several_holders(self):
        both = role_block("android.app.role.SMS", "com.oneplus.mms", "com.android.messaging")
        commas = role_block("android.app.role.SMS", "com.oneplus.mms,com.android.messaging")
        for roles in (both, commas):
            text = "{\n" + user_state(0, roles, True) + "}\n"
            self.assertEqual(adb.parse_dumpsys_role(text),
                             {"android.app.role.SMS": ["com.android.messaging", "com.oneplus.mms"]})

    def test_unparseable_is_none(self):
        good = "{\n" + user_state(0, self.SMS, True) + "}\n"
        self.assertIsNotNone(adb.parse_dumpsys_role(good))
        two_user_0 = ("{\n  user_states=[\n" + user_state(0, self.SMS, False) + user_state(0, self.SMS, False)
                      + "  ]\n}\n")
        cases = {
            "empty": "",
            "denied": "Permission Denial: can't dump role from pid=1\n",
            "truncated": good[:-3],
            "trailing": good + "}\n",
            "no user 0": good.replace("user_id=0", "user_id=10"),
            "two user 0": two_user_0,
            "no roles": good.replace("    roles=[\n" + self.SMS + "    ]\n", ""),
            "bad holder": good.replace("com.oneplus.mms", "com.oneplus.mms; rm"),
            "two names": good.replace("        name=android.app.role.SMS\n",
                                      "        name=android.app.role.SMS\n        name=android.app.role.HOME\n"),
            "duplicate role": good.replace(self.SMS, self.SMS + self.SMS),
            "odd line": good.replace("    version=1\n", "    version 1\n"),
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.assertIsNone(adb.parse_dumpsys_role(text))


class Android16Tests(unittest.TestCase):
    def test_roles_plan_common_at_sdk_36(self):
        device = Android16Phone()
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "--json", "roles")
            self.assertEqual(code, 0, err)
            data = json.loads(out)
            self.assertTrue(data["roles_supported"])
            self.assertEqual(data["roles"], PIXEL)
            self.assertEqual(data["home_activities"],
                             ["com.android.settings/.FallbackHome",
                              "com.google.android.apps.nexuslauncher/.NexusLauncherActivity"])
            code, out, err = sim.run_cli(device, "plan", "--profile", "generic-android")
            self.assertEqual(code, 0, err)
            self.assertIn("Android 16", out)
            code, out, err = sim.run_cli(device, "common", "--json")
            self.assertEqual(code, 0, err)
            data = json.loads(out)
            self.assertEqual(data["sdk"], 36)
            self.assertTrue(data["tested_android"])
            self.assertIn(FEEDBACK, [row["package"] for row in data["rows"]])
            found = {c["check"]: c for c in checks.verify_checks(device.serial, read_only=True)}
            self.assertEqual(found["Android"]["status"], "PASS")
            code, out, err = sim.run_cli(device, "disable", FEEDBACK)
            self.assertEqual(code, 0, out + err)
        self.assertIn(FEEDBACK, device.disabled)

    def test_holders_joined_by_semicolon(self):
        """RoleShellCommand prints every holder on one line joined by ";"."""
        joined = subprocess.CompletedProcess([], 0, "com.example.one;com.example.two\n", "")
        with mock.patch.object(adb, "adb_run", return_value=joined):
            holders, supported = adb.role_holders("S", sdk=36)
        self.assertTrue(supported)
        self.assertEqual(holders["DIALER"], ["com.example.one", "com.example.two"])


if __name__ == "__main__":
    unittest.main()
