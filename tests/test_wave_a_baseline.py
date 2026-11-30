"""Backups record notification state and the journal; journal packages may be disabled again.

Uses the fake ADB transport from test_simulation. The `dumpsys package` sample below is written by
hand in the Android 13+ format; package hashes and paths are synthetic.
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
WELLBEING = "com.google.android.apps.wellbeing"
FEEDBACK = "com.google.android.feedback"
MUSIC = "com.google.android.apps.youtube.music"

DUMPSYS_PACKAGE = """\
Database versions:
  Internal:
    sdkVersion=36 databaseVersion=3
    fingerprint=test/fingerprint

Verifiers:
  Required: com.android.vending (uid=10071)

Packages:
  Package [com.google.android.apps.youtube.music] (8f3a1c2):
    appId=10187
    pkg=Package{5b2d9e0 com.google.android.apps.youtube.music}
    codePath=/product/app/YouTubeMusicPrebuilt
    versionCode=71234540 minSdk=26 targetSdk=35
    flags=[ SYSTEM HAS_CODE ALLOW_CLEAR_USER_DATA ]
    requested permissions:
      android.permission.INTERNET
      android.permission.POST_NOTIFICATIONS
    install permissions:
      android.permission.INTERNET: granted=true
      android.permission.WAKE_LOCK: granted=true
    User 0: ceDataInode=4423 installed=true hidden=false suspended=false distractionFlags=0 stopped=false notLaunched=false enabled=0 instant=false virtual=false
      gids=[3003]
      runtime permissions:
        android.permission.POST_NOTIFICATIONS: granted=true, flags=[ USER_SET|USER_SENSITIVE_WHEN_GRANTED|USER_SENSITIVE_WHEN_DENIED]
        android.permission.READ_MEDIA_AUDIO: granted=false, flags=[ USER_SENSITIVE_WHEN_GRANTED|USER_SENSITIVE_WHEN_DENIED]
  Package [com.google.android.apps.wellbeing] (41c77ab):
    appId=10154
    pkg=Package{0c11f42 com.google.android.apps.wellbeing}
    codePath=/product/priv-app/WellbeingPrebuilt
    versionCode=1001 minSdk=31 targetSdk=35
    flags=[ SYSTEM HAS_CODE ]
    requested permissions:
      android.permission.POST_NOTIFICATIONS
    install permissions:
      android.permission.POST_NOTIFICATIONS: granted=true
    User 0: ceDataInode=4410 installed=true hidden=false suspended=false distractionFlags=0 stopped=false notLaunched=false enabled=0 instant=false virtual=false
      gids=[3003]
      runtime permissions:
        android.permission.POST_NOTIFICATIONS: granted=false, flags=[ USER_SET|USER_FIXED|USER_SENSITIVE_WHEN_GRANTED|USER_SENSITIVE_WHEN_DENIED]
    User 10: ceDataInode=8812 installed=true hidden=false suspended=false distractionFlags=0 stopped=true notLaunched=true enabled=0 instant=false virtual=false
      runtime permissions:
        android.permission.POST_NOTIFICATIONS: granted=true, flags=[ USER_SET ]
  Package [com.google.android.feedback] (2a90b31):
    appId=10133
    pkg=Package{77e01d5 com.google.android.feedback}
    codePath=/product/priv-app/GoogleFeedback
    versionCode=36 minSdk=29 targetSdk=33
    flags=[ SYSTEM HAS_CODE ]
    requested permissions:
      android.permission.INTERNET
    install permissions:
      android.permission.INTERNET: granted=true
    User 0: ceDataInode=4398 installed=true hidden=false suspended=false distractionFlags=0 stopped=false notLaunched=false enabled=0 instant=false virtual=false
      gids=[3003]
      runtime permissions:
        android.permission.ACCESS_FINE_LOCATION: granted=false, flags=[ USER_SENSITIVE_WHEN_GRANTED ]

Hidden system packages:
  Package [com.google.android.feedback] (1f00aa2):
    appId=10133
    codePath=/product/priv-app/GoogleFeedback
    install permissions:
      android.permission.POST_NOTIFICATIONS: granted=true
    User 0: ceDataInode=0 installed=true
      runtime permissions:
        android.permission.POST_NOTIFICATIONS: granted=true, flags=[ ]

Shared users:
  SharedUser [android.uid.system] (6d2c0f1):
    userId=1000
    User 0:
      runtime permissions:
        android.permission.POST_NOTIFICATIONS: granted=true, flags=[ SYSTEM_FIXED ]
"""


def pixel(sdk: int = 36) -> sim.FakeDevice:
    device = sim.device_for(
        profiles.load_profile("google-pixel-8"), serial="ABC123", build="BP2A", fingerprint=FINGERPRINT
    )
    device.props["ro.build.version.sdk"] = str(sdk)
    device.dumpsys_package = DUMPSYS_PACKAGE
    return device


def call(func, *args, **kwargs):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            result = func(*args, **kwargs)
        except SystemExit as exc:
            result = ("exit", exc.code)
    return result, stdout.getvalue(), stderr.getvalue()


def new_meta() -> dict:
    meta_path = max(adb.BACKUP_DIR.glob("*/meta.json"), key=lambda path: path.parent.name)
    return json.loads(meta_path.read_text(encoding="utf-8"))


def journal(serial: str, *packages: str) -> dict:
    applied = {"packages": {name: {"why": "manual", "backup": "2026-10-30T00:00:00+00:00"} for name in packages}}
    adb.save_applied(serial, applied)
    return adb.load_applied(serial)


class ParseNotificationGrantsTests(unittest.TestCase):
    def test_captured_sample(self):
        self.assertEqual(
            adb.parse_notification_grants(DUMPSYS_PACKAGE),
            {MUSIC: True, WELLBEING: False},
        )

    def test_install_time_section_is_not_runtime(self):
        text = (
            "Packages:\n"
            "  Package [com.example.app] (1):\n"
            "    install permissions:\n"
            "      android.permission.POST_NOTIFICATIONS: granted=true\n"
            "    User 0: installed=true\n"
            "      gids=[3003]\n"
        )
        self.assertEqual(adb.parse_notification_grants(text), {})

    def test_empty_and_garbage(self):
        self.assertEqual(adb.parse_notification_grants(""), {})
        self.assertEqual(adb.parse_notification_grants("Can't find service: package"), {})


class NotificationGrantsTests(unittest.TestCase):
    def test_sdk_33_reads_dumpsys_once(self):
        device = pixel(33)
        with sim.simulated(device, backup=False), mock.patch.object(device, "shell", wraps=device.shell) as spy:
            self.assertEqual(adb.notification_grants(device.serial), {MUSIC: True, WELLBEING: False})
            self.assertEqual([c.args[0] for c in spy.call_args_list].count("dumpsys package"), 1)

    def test_sdk_32_is_empty_without_dumpsys(self):
        device = pixel(32)
        with sim.simulated(device, backup=False), mock.patch.object(device, "shell", wraps=device.shell) as spy:
            self.assertEqual(adb.notification_grants(device.serial), {})
            self.assertNotIn("dumpsys package", [c.args[0] for c in spy.call_args_list])


class BackupMetaTests(unittest.TestCase):
    def test_backup_records_notifications_and_journal(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            journal(device.serial, FEEDBACK, WELLBEING)
            with mock.patch.object(device, "shell", wraps=device.shell) as spy:
                code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 0, out + err)
            self.assertEqual([c.args[0] for c in spy.call_args_list].count("dumpsys package"), 1)
            meta = new_meta()
            self.assertEqual(meta["notifications"], {MUSIC: True, WELLBEING: False})
            self.assertEqual(meta["journal_disabled"], sorted([FEEDBACK, WELLBEING]))

    def test_backup_without_journal(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(new_meta()["journal_disabled"], [])

    def test_dumpsys_failure_still_backs_up(self):
        device = pixel()
        device.dumpsys_package = None
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(new_meta()["notifications"], {})
            self.assertIn("notification", err)

    def test_dumpsys_timeout_still_backs_up(self):
        device = pixel()
        real = device.run

        def run(args, serial=None, timeout=120):
            if args == ["shell", "dumpsys package"]:
                raise adb.AdbError("adb timed out after 120s: adb shell dumpsys package")
            return real(args, serial=serial, timeout=timeout)

        with sim.simulated(device, backup=False), mock.patch.object(adb, "adb_run", side_effect=run):
            code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(new_meta()["notifications"], {})
            self.assertIn("timed out", err)

    def test_sdk_32_backup_has_empty_notifications(self):
        device = pixel(32)
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(new_meta()["notifications"], {})
            self.assertNotIn("notification", err)


class JournalBaselineTests(unittest.TestCase):
    """A package the tool disabled (journal) and later enabled again, e.g. while bisecting."""

    def setUp(self):
        self.device = pixel()
        # The newest backup was made while the tool had WELLBEING disabled.
        self.device.enabled.discard(WELLBEING)
        self.device.disabled.add(WELLBEING)
        self.device.enabled.discard(MUSIC)
        self.device.disabled.add(MUSIC)

    def reenable(self, *packages):
        for package in packages:
            self.device.disabled.discard(package)
            self.device.enabled.add(package)

    def test_journal_package_disabled_again(self):
        with sim.simulated(self.device) as device:
            _, meta = adb.latest_backup(device.serial)
            applied = journal(device.serial, WELLBEING)
            self.reenable(WELLBEING)
            result, out, err = call(phone.disable_one, device.serial, WELLBEING, meta, applied, journal_baseline=True)
            self.assertIs(result, True, out + err)
            self.assertIn(f"DISABLED {WELLBEING}", out)
            self.assertIn(WELLBEING, device.disabled)
            self.assertIn(WELLBEING, adb.load_applied(device.serial)["packages"])

    def test_without_flag_still_skips(self):
        with sim.simulated(self.device) as device:
            _, meta = adb.latest_backup(device.serial)
            applied = journal(device.serial, WELLBEING)
            self.reenable(WELLBEING)
            result, out, err = call(phone.disable_one, device.serial, WELLBEING, meta, applied)
            self.assertIs(result, False)
            self.assertIn(f"SKIP {WELLBEING}: already disabled at backup time", out)
            self.assertNotIn(WELLBEING, device.disabled)

    def test_package_not_in_journal_is_unaffected(self):
        with sim.simulated(self.device) as device:
            _, meta = adb.latest_backup(device.serial)
            applied = journal(device.serial, WELLBEING)
            self.reenable(MUSIC)
            result, out, err = call(phone.disable_one, device.serial, MUSIC, meta, applied, journal_baseline=True)
            self.assertIs(result, False)
            self.assertIn(f"SKIP {MUSIC}: already disabled at backup time", out)
            self.assertNotIn(MUSIC, device.disabled)
            self.assertNotIn(MUSIC, adb.load_applied(device.serial)["packages"])

    def test_flag_keeps_protected_and_already_disabled_rules(self):
        with sim.simulated(self.device) as device:
            _, meta = adb.latest_backup(device.serial)
            applied = journal(device.serial, WELLBEING, "com.android.systemui")
            result, out, err = call(phone.disable_one, device.serial, WELLBEING, meta, applied, journal_baseline=True)
            self.assertIs(result, False)
            self.assertIn(f"SKIP {WELLBEING}: already disabled", out)
            result, out, err = call(
                phone.disable_one, device.serial, "com.android.systemui", meta, applied, journal_baseline=True
            )
            self.assertEqual(result, ("exit", 2))
            self.assertIn("protected", err)


class RestoreFromBackupTests(unittest.TestCase):
    def test_journal_disabled_are_candidates(self):
        device = pixel()
        device.enabled.discard(WELLBEING)
        device.disabled.add(WELLBEING)
        device.enabled.discard(MUSIC)
        device.disabled.add(MUSIC)
        with sim.simulated(device):
            folder, meta = adb.latest_backup(device.serial)
            meta["journal_disabled"] = [WELLBEING]
            adb.write_json(folder / "meta.json", meta)
            code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder))
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"  {WELLBEING}", out)
            self.assertNotIn(f"  {MUSIC}", out)
            code, out, err = sim.run_cli(device, "restore", "--from-backup", str(folder), "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn(WELLBEING, device.disabled)
            self.assertIn(MUSIC, device.disabled)


if __name__ == "__main__":
    unittest.main()
