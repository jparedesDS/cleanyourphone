"""Silence (revoke POST_NOTIFICATIONS on Android 13+) and its undo, on the fake ADB transport.

Also covers the Task A3 review leftovers: a corrupt journal leaves no partial backup, a stale journal
entry is no baseline for `disable_one`, and a backup warns when no notification state was parsed.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import adb  # noqa: E402
import phone  # noqa: E402
import profiles  # noqa: E402
import test_simulation as sim  # noqa: E402

FINGERPRINT = "google/shiba/shiba:16/BP2A.250705.008/1234567:user/release-keys"
MUSIC = "com.google.android.apps.youtube.music"
WELLBEING = "com.google.android.apps.wellbeing"
FEEDBACK = "com.google.android.feedback"
POST = "android.permission.POST_NOTIFICATIONS"


def pixel(sdk: int = 33) -> sim.FakeDevice:
    device = sim.device_for(
        profiles.load_profile("google-pixel-8"), serial="ABC123", build="BP2A", fingerprint=FINGERPRINT
    )
    device.props["ro.build.version.sdk"] = str(sdk)
    device.props["ro.build.version.release"] = str(sdk - 20)
    # Every installed app requested the permission and has it, except FEEDBACK (never requested).
    device.notifications = {package: True for package in device.installed if package != FEEDBACK}
    return device


def backup(device) -> None:
    code, out, err = sim.run_cli(device, "backup")
    assert code == 0, out + err


def journal(serial: str) -> dict:
    return adb.load_applied(serial)


def commands(spy) -> list:
    return [c.args[0] for c in spy.call_args_list]


def call(func, *args, **kwargs):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            result = func(*args, **kwargs)
        except SystemExit as exc:
            result = ("exit", exc.code)
    return result, stdout.getvalue(), stderr.getvalue()


class SilenceTests(unittest.TestCase):
    def test_sdk_33_revokes_and_journals(self):
        device = pixel(33)
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", MUSIC, WELLBEING)
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SILENCED {MUSIC}", out)
            self.assertIn(f"SILENCED {WELLBEING}", out)
            self.assertFalse(device.notifications[MUSIC])
            self.assertFalse(device.notifications[WELLBEING])
            record = journal(device.serial)["silenced"][MUSIC]
            self.assertEqual(set(record), {"at", "why", "backup"})
            self.assertEqual(record["why"], "manual")
            self.assertTrue(record["backup"])
            self.assertEqual(journal(device.serial)["packages"], {})

    def test_sdk_32_is_unsupported_and_records_nothing(self):
        device = pixel(32)
        with sim.simulated(device, backup=False):
            backup(device)
            with mock.patch.object(device, "shell", wraps=device.shell) as spy:
                code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertEqual(code, 2)
            self.assertIn(
                "silence_unsupported: Android 12 or older has no notification permission. "
                f"Run: cleanyourphone ads open {MUSIC} --notifications",
                err,
            )
            self.assertFalse(any(c.startswith("pm revoke") for c in commands(spy)))
            self.assertTrue(device.notifications[MUSIC])
            self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_more_than_five_refused(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            backup(device)
            many = [f"com.example.app{i}" for i in range(6)]
            code, out, err = sim.run_cli(device, "silence", *many)
            self.assertEqual(code, 2)
            self.assertIn("at most 5", err)

    def test_protected_refused(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", "com.android.systemui")
            self.assertEqual(code, 2)
            self.assertIn("protected", err)
            self.assertTrue(device.notifications["com.android.systemui"])

    def test_role_holders_refused(self):
        device = pixel()
        device.roles["EMERGENCY"] = [WELLBEING]
        cases = {
            "com.google.android.dialer": "DIALER",
            "com.google.android.apps.messaging": "SMS",
            "com.google.android.apps.nexuslauncher": "HOME",
            WELLBEING: "EMERGENCY",
            "com.google.android.inputmethod.latin": "keyboard",
        }
        with sim.simulated(device, backup=False):
            backup(device)
            for package, role in cases.items():
                with self.subTest(package=package):
                    code, out, err = sim.run_cli(device, "silence", package)
                    self.assertEqual(code, 2, out + err)
                    self.assertIn(role, err)
                    self.assertTrue(device.notifications[package])
            self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_requires_backup_for_this_build(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertEqual(code, 2)
            self.assertIn("no backup", err)
            backup(device)
            device.props["ro.build.fingerprint"] = "google/shiba/shiba:16/NEWBUILD/1:user/release-keys"
            code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertEqual(code, 2)
            self.assertIn("different build", err)
            self.assertTrue(device.notifications[MUSIC])

    def test_backup_without_notification_state_refused(self):
        device = pixel()
        with sim.simulated(device):  # the old-style backup has no `notifications`
            code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertEqual(code, 2)
            self.assertIn("no notification state", err)
            self.assertTrue(device.notifications[MUSIC])

    def test_never_requested_is_skipped(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", FEEDBACK, MUSIC)
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {FEEDBACK}: nothing to silence", out)
            self.assertIn(f"SILENCED {MUSIC}", out)
            self.assertEqual(sorted(journal(device.serial)["silenced"]), [MUSIC])

    def test_revoke_error_markers_are_skips(self):
        for marker in (
            f"java.lang.SecurityException: Package {MUSIC} has not requested permission {POST}",
            f"java.lang.SecurityException: Permission {POST} requested by {MUSIC} is not a changeable permission type",
            f"java.lang.IllegalArgumentException: Unknown permission: {POST}",
        ):
            with self.subTest(marker=marker):
                device = pixel()
                real = device.permission

                def permission(verb, parts, marker=marker, real=real):
                    if verb == "revoke":
                        return device.result(255, err="Exception occurred while executing 'revoke':\n" + marker)
                    return real(verb, parts)

                device.permission = permission
                with sim.simulated(device, backup=False):
                    backup(device)
                    code, out, err = sim.run_cli(device, "silence", MUSIC)
                    self.assertEqual(code, 0, out + err)
                    self.assertIn(f"SKIP {MUSIC}: nothing to silence", out)
                    self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_other_revoke_error_fails_the_batch_and_grants_back(self):
        device = pixel()
        real = device.permission

        def permission(verb, parts):
            if verb == "revoke" and parts[2] == WELLBEING:
                return device.result(255, err="Exception occurred while executing 'revoke':\n"
                                     "java.lang.SecurityException: grantRuntimePermission: Neither user 2000 "
                                     "nor current process has android.permission.REVOKE_RUNTIME_PERMISSIONS.")
            return real(verb, parts)

        device.permission = permission
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", MUSIC, WELLBEING)
            self.assertEqual(code, 2)
            self.assertIn("pm revoke refused", err)
            self.assertNotIn("Security settings", err)  # brand hint only on Xiaomi/Oppo-family phones
            self.assertTrue(device.notifications[MUSIC])
            self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_already_silenced_is_skipped(self):
        device = pixel()
        device.notifications[WELLBEING] = False
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", WELLBEING)
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {WELLBEING}: already silenced", out)
            # Granted at backup time, revoked since by the person: still a skip, not journaled.
            device.notifications[MUSIC] = True
            backup(device)
            device.notifications[MUSIC] = False
            code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {MUSIC}: already silenced", out)
            self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_read_back_failure_grants_the_batch_back(self):
        device = pixel()
        device.grant_ignored = {WELLBEING}  # its revoke "succeeds" but nothing changes
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", MUSIC, WELLBEING)
            self.assertEqual(code, 2, out + err)
            self.assertIn(f"notifications are still on for {WELLBEING}", err)
            self.assertIn("granted back", err)
            self.assertTrue(device.notifications[MUSIC])
            self.assertTrue(device.notifications[WELLBEING])
            self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_unsilence_grants_and_clears_journal(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            backup(device)
            self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
            code, out, err = sim.run_cli(device, "unsilence", MUSIC)
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"UNSILENCED {MUSIC}", out)
            self.assertTrue(device.notifications[MUSIC])
            self.assertEqual(journal(device.serial)["silenced"], {})


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.device = pixel()

    def change(self, device):
        backup(device)
        self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
        self.assertEqual(sim.run_cli(device, "disable", WELLBEING)[0], 0)

    def test_dry_run_lists_both(self):
        with sim.simulated(self.device, backup=False) as device:
            self.change(device)
            code, out, err = sim.run_cli(device, "restore", "--dry-run")
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"WOULD UNSILENCE {MUSIC}", out)
            self.assertIn(f"WOULD ENABLE {WELLBEING}", out)
            self.assertLess(out.index("WOULD UNSILENCE"), out.index("WOULD ENABLE"))
            self.assertFalse(device.notifications[MUSIC])
            self.assertIn(WELLBEING, device.disabled)

    def test_grants_then_enables(self):
        with sim.simulated(self.device, backup=False) as device:
            self.change(device)
            with mock.patch.object(device, "shell", wraps=device.shell) as spy:
                code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            sent = commands(spy)
            grant = sent.index(f"pm grant {MUSIC} {POST}")
            enable = sent.index(f"pm enable {WELLBEING}")
            self.assertLess(grant, enable)
            self.assertTrue(device.notifications[MUSIC])
            self.assertIn(WELLBEING, device.enabled)
            state = journal(device.serial)
            self.assertEqual(state["silenced"], {})
            self.assertEqual(state["packages"], {})

    def test_from_backup_regrant_needs_yes(self):
        with sim.simulated(self.device, backup=False) as device:
            backup(device)
            folder, _ = adb.latest_backup(device.serial)
            self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
            adb.save_applied(device.serial, {"packages": {}})  # the journal is lost
            code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder))
            self.assertEqual(code, 0, out + err)
            self.assertIn("notifications off now but on at backup time", out)
            self.assertIn(f"  {MUSIC}", out)
            self.assertIn("--yes", out)
            self.assertFalse(device.notifications[MUSIC])
            code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder), "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"UNSILENCED {MUSIC}", out)
            self.assertTrue(device.notifications[MUSIC])

    def test_from_backup_treats_journal_silenced_as_ours(self):
        with sim.simulated(self.device, backup=False) as device:
            backup(device)
            self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
            backup(device)  # made while MUSIC is silenced by this tool
            folder, meta = adb.latest_backup(device.serial)
            self.assertFalse(meta["notifications"][MUSIC])
            self.assertEqual(meta["journal_silenced"], [MUSIC])
            code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder), "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertTrue(device.notifications[MUSIC])


def full_dumps(spy) -> int:
    return commands(spy).count("dumpsys package")


def per_package_dumps(spy) -> list:
    return [c for c in commands(spy) if c.startswith("dumpsys package ")]


class FixRoundOneTests(unittest.TestCase):
    """Never-touch apps, alarm apps, restore that always finishes, and per-package reads."""

    def test_never_list_refused_like_disable(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            backup(device)
            with mock.patch.object(phone.profiles, "never_for_phone", return_value={MUSIC}):
                code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertEqual(code, 2)
            self.assertIn(f"refusing {MUSIC}: the matching profile marks it as never-touch.", err)
            self.assertTrue(device.notifications[MUSIC])
            self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_alarm_apps_refused(self):
        device = pixel()
        for package in ("com.example.alarmapp", "com.example.otherclock"):
            device.enabled.add(package)
            device.notifications[package] = True
        device.alarms = ["com.example.alarmapp", "com.example.otherclock"]
        with sim.simulated(device, backup=False):
            backup(device)
            for package in ("com.example.alarmapp", "com.example.otherclock", "com.google.android.deskclock",
                            "com.android.deskclock", "com.sec.android.app.clockpackage", "com.oneplus.deskclock"):
                with self.subTest(package=package):
                    code, out, err = sim.run_cli(device, "silence", package)
                    self.assertEqual(code, 2, out + err)
                    self.assertIn(
                        f"refusing {package}: it shows your alarms; silencing it can hide the alarm screen", err
                    )
            self.assertTrue(device.notifications["com.example.alarmapp"])
            self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_default_alarm_app_refused(self):
        device = pixel()
        device.enabled.add("com.example.alarmapp")
        device.notifications["com.example.alarmapp"] = True
        device.alarms = ["com.example.alarmapp"]
        real = device.shell

        def shell(command):  # the query lists nothing; only the default resolver names it
            if command.startswith("cmd package query-activities") and "SET_ALARM" in command:
                return device.result(out="No activities found\n")
            return real(command)

        with sim.simulated(device, backup=False), mock.patch.object(device, "shell", side_effect=shell):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", "com.example.alarmapp")
            self.assertEqual(code, 2, out + err)
            self.assertIn("it shows your alarms", err)

    def test_unreadable_alarm_resolver_refuses(self):
        device = pixel()
        device.alarms = None
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertEqual(code, 2)
            self.assertIn("cannot read which app shows your alarms", err)
            self.assertTrue(device.notifications[MUSIC])

    def test_sdk_32_hints_every_package(self):
        device = pixel(32)
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "silence", MUSIC, WELLBEING)
            self.assertEqual(code, 2)
            self.assertIn(f"cleanyourphone ads open {MUSIC} --notifications", err)
            self.assertIn(f"cleanyourphone ads open {WELLBEING} --notifications", err)

    def test_batch_of_five_reads_grants_per_package(self):
        device = pixel()
        holders = {pkg for values in device.roles.values() for pkg in values} | {device.ime}
        five = sorted(
            pkg for pkg in device.notifications
            if not phone.protected.reason(pkg) and pkg not in holders and "clock" not in pkg
        )[:5]
        self.assertEqual(len(five), 5)
        with sim.simulated(device, backup=False):
            backup(device)
            with mock.patch.object(device, "shell", wraps=device.shell) as spy:
                code, out, err = sim.run_cli(device, "silence", *five)
            self.assertEqual(code, 0, out + err)
            self.assertEqual(sorted(journal(device.serial)["silenced"]), five)
            self.assertEqual(full_dumps(spy), 0)
            self.assertLessEqual(len(per_package_dumps(spy)), 2 * len(five))
            with mock.patch.object(device, "shell", wraps=device.shell) as spy:
                code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(full_dumps(spy), 0)
            self.assertTrue(all(device.notifications[pkg] for pkg in five))

    def test_refused_grant_still_enables_packages(self):
        device = pixel()
        real = device.permission

        def permission(verb, parts):
            if verb == "grant" and parts[2] == MUSIC:
                return device.result(255, err="Exception occurred while executing 'grant':\n"
                                     "java.lang.SecurityException: grant refused\n")
            return real(verb, parts)

        with sim.simulated(device, backup=False):
            backup(device)
            self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
            self.assertEqual(sim.run_cli(device, "disable", WELLBEING)[0], 0)
            device.permission = permission
            code, out, err = sim.run_cli(device, "restore")
            self.assertNotEqual(code, 0)
            self.assertIn("incomplete", err)
            self.assertIn(f"still silenced: {MUSIC}", err)
            self.assertIn(WELLBEING, device.enabled)
            self.assertFalse(device.notifications[MUSIC])
            state = journal(device.serial)
            self.assertIn(MUSIC, state["silenced"])
            self.assertEqual(state["packages"], {})

    def test_unlisted_grant_keeps_record(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            backup(device)
            self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
            del device.notifications[MUSIC]  # still installed, no longer lists the permission
            code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"NOTE {MUSIC}", out)
            self.assertIn(MUSIC, journal(device.serial)["silenced"])

    def test_from_backup_regrant_and_enable(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            backup(device)
            folder, _ = adb.latest_backup(device.serial)
            self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
            self.assertEqual(sim.run_cli(device, "disable", WELLBEING)[0], 0)
            adb.save_applied(device.serial, {"packages": {}})  # the journal is lost
            code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder))
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"  {MUSIC}", out)
            self.assertIn(f"  {WELLBEING}", out)
            self.assertFalse(device.notifications[MUSIC])
            self.assertIn(WELLBEING, device.disabled)
            code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder), "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertTrue(device.notifications[MUSIC])
            self.assertIn(WELLBEING, device.enabled)
            self.assertLess(out.index(f"UNSILENCED {MUSIC}"), out.index(f"ENABLED {WELLBEING}"))

    def test_from_backup_dumpsys_failure_still_enables(self):
        device = pixel()
        real = device.shell

        def shell(command):
            if command == "dumpsys package":
                return device.result(1, err="Can't find service: package\n")
            return real(command)

        with sim.simulated(device, backup=False):
            backup(device)
            folder, _ = adb.latest_backup(device.serial)
            self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
            self.assertEqual(sim.run_cli(device, "disable", WELLBEING)[0], 0)
            adb.save_applied(device.serial, {"packages": {}})
            with mock.patch.object(device, "shell", side_effect=shell):
                code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder))
                self.assertEqual(code, 0, out + err)
                self.assertIn(f"  {WELLBEING}", out)
                self.assertIn("cannot read notification permissions", err)
                code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder), "--yes")
            self.assertNotEqual(code, 0)
            self.assertIn("incomplete", err)
            self.assertIn(WELLBEING, device.enabled)


class ReportTests(unittest.TestCase):
    def test_report_lists_silenced(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            backup(device)
            self.assertEqual(sim.run_cli(device, "silence", MUSIC)[0], 0)
            code, out, err = sim.run_cli(device, "--json", "report")
            data = json.loads(out[out.index("{"):])
            self.assertIn(MUSIC, data["silenced"])
            self.assertIs(data["identified"], True)
            text = Path(data["path"]).read_text(encoding="utf-8")
            self.assertIn("## Notifications silenced by this tool", text)
            self.assertIn(f"`{MUSIC}`", text)


class ReviewLeftoverTests(unittest.TestCase):
    def test_corrupt_journal_leaves_no_backup(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            key = adb.device_key(device.serial)
            adb.write_json(adb.APPLIED_PATH, {"devices": {key: {"packages": []}}})
            code, out, err = sim.run_cli(device, "backup")
            self.assertNotEqual(code, 0)
            self.assertIn("corrupt", err)
            self.assertEqual(list(adb.BACKUP_DIR.glob("*/meta.json")), [])
            self.assertFalse(adb.BACKUP_DIR.exists() and any(adb.BACKUP_DIR.iterdir()))

    def test_stale_journal_entry_is_no_baseline(self):
        device = pixel()
        stale = "com.example.reinstalled"
        with sim.simulated(device) as device:
            _, meta = adb.latest_backup(device.serial)
            device.enabled.add(stale)  # installed after the backup, journal entry from long ago
            adb.save_applied(device.serial, {"packages": {stale: {"why": "manual", "backup": "old"}}})
            applied = adb.load_applied(device.serial)
            result, out, err = call(phone.disable_one, device.serial, stale, meta, applied, journal_baseline=True)
            self.assertEqual(result, ("exit", 2))
            self.assertIn("not installed and enabled in the backup", err)
            self.assertIn(stale, device.enabled)

    def test_backup_warns_when_no_notification_entry_parsed(self):
        device = pixel(33)
        device.notifications = None
        device.dumpsys_package = "Packages:\n  Package [com.example.app] (1):\n    User 0: installed=true\n"
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 0, out + err)
            self.assertIn("listed no notification permission", err)

    def test_backup_below_33_does_not_warn(self):
        device = pixel(32)
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn("notification", err)


class FinalReviewTests(unittest.TestCase):
    def test_off_at_backup_but_on_now_asks_for_a_new_backup(self):
        device = pixel()
        device.notifications[MUSIC] = False
        with sim.simulated(device, backup=False):
            backup(device)
            device.notifications[MUSIC] = True  # turned on by hand after the backup
            code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {MUSIC}: notifications were off at backup time; run `backup` again", out)
            self.assertNotIn("already silenced", out)
            self.assertTrue(device.notifications[MUSIC])
            self.assertEqual(journal(device.serial).get("silenced", {}), {})

    def test_unsilence_outside_the_journal_says_so(self):
        device = pixel()
        device.notifications[MUSIC] = False
        with sim.simulated(device, backup=False):
            backup(device)
            code, out, err = sim.run_cli(device, "unsilence", MUSIC)
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"NOTE: {MUSIC} was not silenced by CleanYourPhone", out)
            self.assertIn(f"UNSILENCED {MUSIC}", out)
            self.assertTrue(device.notifications[MUSIC])
            # A journaled one gets no note.
            backup(device)  # granted in this backup
            code, out, err = sim.run_cli(device, "silence", MUSIC)
            self.assertIn(f"SILENCED {MUSIC}", out)
            code, out, err = sim.run_cli(device, "unsilence", MUSIC)
            self.assertIn(f"UNSILENCED {MUSIC}", out)
            self.assertNotIn("NOTE:", out)

    def test_profile_alarm_app_is_a_known_clock(self):
        import silence
        self.assertIn("com.qualcomm.qti.poweroffalarm", silence.KNOWN_CLOCKS)


if __name__ == "__main__":
    unittest.main()
