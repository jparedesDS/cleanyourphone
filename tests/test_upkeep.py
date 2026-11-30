"""`recheck`, `reapply`, `export` and `import`: survive system updates, resets and a second phone.

Runs the real CLI against the fake ADB transport (see test_simulation.py). "The system turned an
app back on" is played by changing the fake phone's state behind the tool's back.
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
import phone  # noqa: E402
import protected  # noqa: E402
import upkeep  # noqa: E402
import test_silence as ts  # noqa: E402
import test_simulation as sim  # noqa: E402

WELLBEING = "com.google.android.apps.wellbeing"
FEEDBACK = "com.google.android.feedback"
TURBO = "com.google.android.apps.turbo"
PHOTOS = "com.google.android.apps.photos"
MAPS = "com.google.android.apps.maps"
DOCS = "com.google.android.apps.docs"
CALENDAR = "com.google.android.calendar"
GMAIL = "com.google.android.gm"
YOUTUBE = "com.google.android.youtube"
KEEP = "com.google.android.keep"
UPDATER = "com.android.updater"
DIALER = "com.google.android.dialer"
OLD_BACKUP = "2026-01-01T00:00:00+00:00"
NEW_FINGERPRINT = "google/shiba/shiba:16/BP2A.250805.001/7654321:user/release-keys"


def make_changes(device, disabled=(), silenced=(), kept=()):
    """Back up, then record changes this tool made (phone state and journal)."""
    ts.backup(device)
    applied = adb.load_applied(device.serial)
    record = {"at": "2026-11-29T10:00:00+00:00", "why": "test", "backup": OLD_BACKUP}
    for package in disabled:
        device.enabled.discard(package)
        device.disabled.add(package)
        applied.setdefault("packages", {})[package] = {**record, "profile": "google-pixel-8"}
    for package in silenced:
        device.notifications[package] = False
        applied.setdefault("silenced", {})[package] = dict(record)
    for package, kind in kept:
        applied.setdefault("kept", {})[package] = {"at": record["at"], "reason": "found by bisect", "kind": kind}
    adb.save_applied(device.serial, applied)


def turn_back_on(device, disabled=(), silenced=()):
    """What a system update does: apps enabled again, notifications granted again."""
    for package in disabled:
        device.disabled.discard(package)
        device.enabled.add(package)
    for package in silenced:
        device.notifications[package] = True


def run(device, *args):
    return sim.run_cli(device, *args)


def recheck_json(device):
    code, out, err = run(device, "recheck", "--json")
    assert code == 0, out + err
    return json.loads(out), err


def writes(device):
    """Every shell command that changes a package or a permission."""
    calls = []
    real = device.run

    def spy(args, serial=None, timeout=120):
        if args and args[0] == "shell" and any(
            args[1].startswith(prefix) for prefix in ("pm disable", "pm enable", "pm revoke", "pm grant")
        ):
            calls.append(args[1])
        return real(args, serial=serial, timeout=timeout)

    return calls, mock.patch.object(adb, "adb_run", side_effect=spy)


class RecheckTests(unittest.TestCase):
    def test_finds_reenabled_and_unsilenced(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING, TURBO], silenced=[GMAIL, YOUTUBE])
            data, _ = recheck_json(device)
            self.assertEqual(
                data, {"reenabled": [], "unsilenced": [], "protected_now": [], "fingerprint_changed": False,
                       "bisect_in_progress": False}
            )
            turn_back_on(device, disabled=[WELLBEING], silenced=[GMAIL])
            data, _ = recheck_json(device)
            self.assertEqual(data["reenabled"], [WELLBEING])
            self.assertEqual(data["unsilenced"], [GMAIL])
            self.assertFalse(data["fingerprint_changed"])
            self.assertEqual(upkeep.recheck(device.serial), data)
            code, out, err = run(device, "recheck")
            self.assertEqual(code, 0, out + err)
            self.assertIn("Turned back on (by an update or by hand): 1", out)
            self.assertNotIn("by the system", out)
            self.assertIn(WELLBEING, out)
            self.assertIn(GMAIL, out)
            self.assertIn("cleanyourphone reapply", out)

    def test_fingerprint_change_is_flagged(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING])
            device.props["ro.build.fingerprint"] = NEW_FINGERPRINT
            data, _ = recheck_json(device)
            self.assertTrue(data["fingerprint_changed"])
            code, out, err = run(device, "recheck")
            self.assertIn("backup", out)

    def test_journal_package_now_protected(self):
        device = ts.pixel()
        device.enabled.add(UPDATER)
        with sim.simulated(device, backup=False):
            make_changes(device, disabled=[UPDATER, WELLBEING])
            data, _ = recheck_json(device)
            self.assertEqual([row["package"] for row in data["protected_now"]], [UPDATER])
            self.assertIn("updater", data["protected_now"][0]["reason"])
            # Turned back on by an update: still not something to re-disable.
            turn_back_on(device, disabled=[UPDATER])
            data, _ = recheck_json(device)
            self.assertNotIn(UPDATER, data["reenabled"])
            self.assertEqual([row["package"] for row in data["protected_now"]], [UPDATER])
            code, out, err = run(device, "recheck")
            self.assertIn(f"cleanyourphone enable {UPDATER}", out)

    def test_kept_apps_are_not_listed(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING, TURBO], silenced=[GMAIL],
                         kept=[(TURBO, "disabled"), (GMAIL, "silenced")])
            turn_back_on(device, disabled=[WELLBEING, TURBO], silenced=[GMAIL])
            data, _ = recheck_json(device)
            self.assertEqual(data["reenabled"], [WELLBEING])
            self.assertEqual(data["unsilenced"], [])

    def test_missing_packages_are_skipped_with_a_message(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING, TURBO], silenced=[GMAIL])
            device.disabled.discard(TURBO)  # an update removed it
            device.notifications.pop(GMAIL)
            device.enabled.discard(GMAIL)
            data, err = recheck_json(device)
            self.assertEqual(data["reenabled"], [])
            self.assertEqual(data["unsilenced"], [])
            self.assertIn(f"SKIP {TURBO}: not installed", err)
            self.assertIn(f"SKIP {GMAIL}: not installed", err)

    def test_sdk_32_does_not_read_notifications(self):
        with sim.simulated(ts.pixel(sdk=32), backup=False) as device:
            make_changes(device, disabled=[WELLBEING])
            applied = adb.load_applied(device.serial)
            applied["silenced"] = {GMAIL: {"at": "x", "why": "test", "backup": OLD_BACKUP}}
            adb.save_applied(device.serial, applied)
            data, err = recheck_json(device)
            self.assertEqual(data["unsilenced"], [])
            self.assertEqual(err.count("cannot be checked on Android"), 1)
            code, out, err = run(device, "reapply")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(out.count("cannot be checked on Android"), 1)

    def test_protected_hint_says_whether_it_is_on(self):
        device = ts.pixel()
        device.enabled.add(UPDATER)
        with sim.simulated(device, backup=False):
            make_changes(device, disabled=[UPDATER])
            code, out, err = run(device, "recheck")
            self.assertIn("it should be on", out)
            self.assertNotIn("It is on", out)
            turn_back_on(device, disabled=[UPDATER])
            code, out, err = run(device, "recheck")
            self.assertIn(f"now protected ({protected.reason(UPDATER)}); leave it on; "
                          f"`cleanyourphone enable {UPDATER}` clears the record", out)
            self.assertNotIn("it should be on", out)


class ReapplyTests(unittest.TestCase):
    def test_dry_run_then_yes_through_batches(self):
        packages = [WELLBEING, FEEDBACK, TURBO, PHOTOS, MAPS, DOCS, CALENDAR]
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=packages, silenced=[GMAIL, YOUTUBE])
            turn_back_on(device, disabled=packages, silenced=[GMAIL])
            calls, spy = writes(device)
            with spy:
                code, out, err = run(device, "reapply")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(calls, [])
            for package in packages:
                self.assertIn(f"WOULD DISABLE {package}", out)
            self.assertIn(f"WOULD SILENCE {GMAIL}", out)
            self.assertNotIn(YOUTUBE, out)
            self.assertIn("--yes", out)

            # The system update came with a new build: back up first, then re-apply.
            ts.backup(device)
            verify = mock.patch.object(checks, "verify_checks", wraps=checks.verify_checks)
            apply = mock.patch.object(upkeep.phone, "apply_rows", wraps=upkeep.phone.apply_rows)
            with verify as verify_spy, apply as apply_spy:
                code, out, err = run(device, "reapply", "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(device.enabled & set(packages), set())
            self.assertFalse(device.notifications[GMAIL])
            self.assertTrue(apply_spy.call_args.kwargs["journal_baseline"])
            # 7 packages: two batches (5 + 2), then one batch of silence; verify after each.
            self.assertEqual(verify_spy.call_count, 3)
            applied = adb.load_applied(device.serial)
            for package in packages:
                # The journal entry is the baseline: the first session's backup and profile stay.
                self.assertEqual(applied["packages"][package]["backup"], OLD_BACKUP)
                self.assertEqual(applied["packages"][package]["profile"], "google-pixel-8")
            self.assertEqual(applied["silenced"][GMAIL]["backup"], OLD_BACKUP)
            data, _ = recheck_json(device)
            self.assertEqual((data["reenabled"], data["unsilenced"]), ([], []))

    def test_refuses_without_a_backup_for_the_new_build(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING])
            turn_back_on(device, disabled=[WELLBEING])
            device.props["ro.build.fingerprint"] = NEW_FINGERPRINT
            calls, spy = writes(device)
            with spy:
                code, out, err = run(device, "reapply", "--yes")
            self.assertEqual(code, 2)
            self.assertIn("different build", err)
            self.assertEqual(calls, [])
            ts.backup(device)
            code, out, err = run(device, "reapply", "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertIn(WELLBEING, device.disabled)

    def test_protected_kept_missing_and_role_holders_are_not_touched(self):
        device = ts.pixel()
        device.enabled.add(UPDATER)
        with sim.simulated(device, backup=False):
            make_changes(device, disabled=[UPDATER, WELLBEING, TURBO, PHOTOS, DIALER],
                         kept=[(TURBO, "disabled")])
            turn_back_on(device, disabled=[UPDATER, WELLBEING, TURBO, DIALER])
            device.disabled.discard(PHOTOS)  # removed by the update
            calls, spy = writes(device)
            with spy:
                code, out, err = run(device, "reapply", "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(calls, [f"pm disable-user --user 0 {WELLBEING}"])
            self.assertIn(f"cleanyourphone enable {UPDATER}", out)
            self.assertIn(f"SKIP {PHOTOS}: not installed", out + err)
            self.assertIn(f"SKIP {DIALER}", out + err)
            self.assertIn(TURBO, device.enabled)
            self.assertIn(UPDATER, device.enabled)

    def test_verify_failure_rolls_the_batch_back(self):
        packages = [WELLBEING, TURBO, PHOTOS]
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=packages)
            turn_back_on(device, disabled=packages)
            real_shell = device.shell

            def shell(command):
                if command == f"pm enable {PHOTOS}":  # the phone says yes but leaves it disabled
                    return device.result(out=f"Package {PHOTOS} new state: enabled\n")
                return real_shell(command)

            with mock.patch.object(device, "shell", side_effect=shell), \
                    mock.patch.object(checks, "has_failures", return_value=True):
                code, out, err = run(device, "reapply", "--yes")
            self.assertEqual(code, 2, out + err)
            self.assertIn("verification failed after batch", err)
            self.assertIn(WELLBEING, device.enabled)
            self.assertIn(TURBO, device.enabled)
            self.assertIn(PHOTOS, device.disabled)
            self.assertIn(f"ROLLBACK FAILED {PHOTOS}", err)
            applied = adb.load_applied(device.serial)
            # Dropped only once the phone confirms the app is on again.
            self.assertNotIn(WELLBEING, applied["packages"])
            self.assertNotIn(TURBO, applied["packages"])
            self.assertIn(PHOTOS, applied["packages"])

    def test_new_backup_after_an_update_lists_journal_packages(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING, TURBO])
            turn_back_on(device, disabled=[WELLBEING])
            device.props["ro.build.fingerprint"] = NEW_FINGERPRINT
            ts.backup(device)
            _, meta = adb.latest_backup(device.serial)
            self.assertEqual(meta["probe"]["fingerprint"], NEW_FINGERPRINT)
            self.assertEqual(meta["journal_disabled"], sorted([WELLBEING, TURBO]))
            code, out, err = run(device, "reapply", "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertIn(WELLBEING, device.disabled)

    def test_nothing_to_do(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING])
            code, out, err = run(device, "reapply", "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertIn("Nothing to turn off again", out)


class ExportTests(unittest.TestCase):
    def test_export_has_no_identifiers(self):
        with sim.simulated(ts.pixel(), backup=False) as device, tempfile.TemporaryDirectory() as temp:
            make_changes(device, disabled=[WELLBEING, TURBO], silenced=[GMAIL], kept=[(TURBO, "disabled")])
            out_file = Path(temp) / "selection.json"
            code, out, err = run(device, "export", "--out", str(out_file))
            self.assertEqual(code, 0, out + err)
            text = out_file.read_text(encoding="utf-8")
            for identifier in (device.serial, device.props["ro.build.fingerprint"], adb.device_key(device.serial)):
                self.assertNotIn(identifier, text)
            data = json.loads(text)
            self.assertEqual(sorted(data), ["android", "brand", "format", "model", "packages", "silenced"])
            self.assertEqual(data["format"], "cleanyourphone-selection/1")
            self.assertEqual(data["packages"], [{"package": WELLBEING, "why": "test"}])
            self.assertEqual(data["silenced"], [{"package": GMAIL, "why": "test"}])
            self.assertEqual(data["model"], device.props["ro.product.model"])

    def test_export_to_stdout(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING])
            code, out, err = run(device, "export")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(json.loads(out)["packages"][0]["package"], WELLBEING)
            self.assertNotIn(device.serial, out)

    def test_export_refuses_to_write_an_identifier(self):
        with sim.simulated(ts.pixel(), backup=False) as device, tempfile.TemporaryDirectory() as temp:
            make_changes(device, disabled=[WELLBEING])
            applied = adb.load_applied(device.serial)
            applied["packages"][WELLBEING]["why"] = f"asked on phone {device.serial}"
            adb.save_applied(device.serial, applied)
            out_file = Path(temp) / "selection.json"
            code, out, err = run(device, "export", "--out", str(out_file))
            self.assertEqual(code, 2)
            self.assertIn("identif", err)
            self.assertFalse(out_file.exists())

    def test_export_cleans_why(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, disabled=[WELLBEING])
            applied = adb.load_applied(device.serial)
            applied["packages"][WELLBEING]["why"] = "ads\n\u001b[31mred\t " + "z" * 300
            adb.save_applied(device.serial, applied)
            code, out, err = run(device, "export")
            self.assertEqual(code, 0, out + err)
            why = json.loads(out)["packages"][0]["why"]
            self.assertTrue(why.startswith("ads [31mred z"))
            self.assertEqual(len(why), 200)


class ImportTests(unittest.TestCase):
    def write(self, temp, content, name="selection.json"):
        path = Path(temp) / name
        if isinstance(content, (bytes, bytearray)):
            path.write_bytes(content)
        else:
            path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def selection(self, packages=(), silenced=()):
        return {
            "format": "cleanyourphone-selection/1", "brand": "google", "model": "Pixel 8", "android": "16",
            "packages": [{"package": p, "why": "ads"} for p in packages],
            "silenced": [{"package": p, "why": "spam"} for p in silenced],
        }

    def test_bad_files_exit_2_and_change_nothing(self):
        huge = json.dumps({**self.selection(), "pad": "x" * (1024 * 1024)})
        cases = {
            "malformed": "{not json",
            "huge": huge,
            "wrong_format": {**self.selection(), "format": "cleanyourphone-selection/2"},
            "no_format": {"packages": []},
            "not_object": [self.selection()],
            "bad_package": self.selection(packages=["not a package"]),
            "bad_rows": {**self.selection(), "packages": "com.example"},
            "binary": b"\xff\xfe\x00garbage",
            "deep": "[" * 200000,
        }
        with sim.simulated(ts.pixel()) as device, tempfile.TemporaryDirectory() as temp:
            calls, spy = writes(device)
            for name, content in cases.items():
                with self.subTest(name), spy:
                    path = self.write(temp, content, name + ".json")
                    code, out, err = run(device, "import", str(path), "--json")
                    self.assertEqual(code, 2, out + err)
                    self.assertIn("error:", err)
                    self.assertEqual(out, "")
            code, out, err = run(device, "import", str(Path(temp) / "missing.json"))
            self.assertEqual(code, 2)
            self.assertEqual(calls, [])

    def test_marks_uninstalled_protected_and_role_holder_rows(self):
        with sim.simulated(ts.pixel()) as device, tempfile.TemporaryDirectory() as temp:
            path = self.write(temp, self.selection(
                packages=[WELLBEING, "com.example.notthere", UPDATER, DIALER, WELLBEING],
                silenced=[GMAIL, "com.google.android.deskclock"],
            ))
            device.enabled.add("com.google.android.deskclock")
            calls, spy = writes(device)
            with spy:
                code, out, err = run(device, "import", str(path), "--json")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(calls, [])
            rows = {(row["kind"], row["package"]): row for row in json.loads(out)["rows"]}
            self.assertEqual(len(rows), 6)
            self.assertEqual(rows[("disabled", WELLBEING)],
                             {"package": WELLBEING, "kind": "disabled", "why": "ads", "installed": True, "blocked": None})
            self.assertFalse(rows[("disabled", "com.example.notthere")]["installed"])
            self.assertIsNone(rows[("disabled", "com.example.notthere")]["blocked"])
            self.assertFalse(rows[("disabled", UPDATER)]["installed"])
            self.assertIn("protected", rows[("disabled", UPDATER)]["blocked"])
            self.assertIn("DIALER", rows[("disabled", DIALER)]["blocked"])
            self.assertIsNone(rows[("silenced", GMAIL)]["blocked"])
            self.assertIn("alarm", rows[("silenced", "com.google.android.deskclock")]["blocked"])
            code, out, err = run(device, "import", str(path))
            self.assertEqual(code, 0, out + err)
            self.assertIn("Nothing was changed", out)
            self.assertIn(f"cleanyourphone disable {WELLBEING}", out)
            self.assertIn(f"cleanyourphone silence {GMAIL}", out)

    def test_why_is_one_line_of_plain_text(self):
        evil = "x\n  cleanyourphone disable com.evil\u001b[2J\t\r" + "y" * 500
        with sim.simulated(ts.pixel()) as device, tempfile.TemporaryDirectory() as temp:
            selection = self.selection(packages=[WELLBEING])
            selection["packages"][0]["why"] = evil
            path = self.write(temp, selection)
            code, out, err = run(device, "import", str(path))
            self.assertEqual(code, 0, out + err)
            self.assertNotIn("\x1b", out)
            self.assertNotIn("\r", out)
            lines = [line for line in out.splitlines() if "cleanyourphone disable com.evil" in line]
            self.assertEqual(len(lines), 1)
            self.assertTrue(lines[0].startswith(f"  DISABLE {WELLBEING} (x cleanyourphone disable com.evil"))
            code, out, err = run(device, "import", str(path), "--json")
            why = json.loads(out)["rows"][0]["why"]
            self.assertTrue(why.startswith("x cleanyourphone disable com.evil [2J y"))
            self.assertLessEqual(len(why), 200)
            self.assertFalse(any(ord(char) < 32 or ord(char) == 127 for char in why))

    def test_silence_rows_on_android_12_are_blocked(self):
        with sim.simulated(ts.pixel(sdk=32)) as device, tempfile.TemporaryDirectory() as temp:
            path = self.write(temp, self.selection(silenced=[GMAIL]))
            code, out, err = run(device, "import", str(path), "--json")
            self.assertEqual(code, 0, out + err)
            row = json.loads(out)["rows"][0]
            self.assertIn("Android 12", row["blocked"])


class DoctorTests(unittest.TestCase):
    def test_doctor_lines(self):
        device = ts.pixel()
        device.enabled.add(UPDATER)
        with sim.simulated(device, backup=False):
            make_changes(device, disabled=[UPDATER, WELLBEING, TURBO], silenced=[GMAIL])
            code, out, err = run(device, "doctor")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn("Turned on .", out)
            self.assertIn("Protected ..", out)
            turn_back_on(device, disabled=[WELLBEING, TURBO], silenced=[GMAIL])
            code, out, err = run(device, "doctor")
            self.assertEqual(code, 0, out + err)
            self.assertIn("Turned on .. 3 app(s) turned back on (by an update or by hand)", out)
            self.assertIn("Protected .. 1 app(s)", out)
            self.assertIn(f"cleanyourphone enable {UPDATER}", out)

    def test_doctor_without_journal_has_no_lines(self):
        with sim.simulated(ts.pixel()) as device:
            code, out, err = run(device, "doctor")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn("Turned on .", out)
            self.assertNotIn("Protected ..", out)

    def test_doctor_on_an_unidentifiable_phone(self):
        device = ts.pixel()
        device.serial = "192.168.1.20:5555"
        device.props["ro.serialno"] = ""
        with sim.simulated(device):
            code, out, err = run(device, "doctor")
            self.assertEqual(code, 0, out + err)
            self.assertIn("cannot identify this phone", out)
            self.assertNotIn("Turned on .", out)


class KeptImportTests(unittest.TestCase):
    def test_kept_packages_are_blocked(self):
        with sim.simulated(ts.pixel(), backup=False) as device, tempfile.TemporaryDirectory() as temp:
            make_changes(device, kept=[(WELLBEING, "disabled"), (GMAIL, "silenced")])
            path = Path(temp) / "selection.json"
            path.write_text(json.dumps({
                "format": "cleanyourphone-selection/1", "brand": "google", "model": "Pixel 8", "android": "16",
                "packages": [{"package": WELLBEING, "why": "ads"}, {"package": TURBO, "why": "ads"}],
                "silenced": [{"package": GMAIL, "why": "spam"}, {"package": WELLBEING, "why": "spam"}],
            }), encoding="utf-8")
            code, out, err = run(device, "import", str(path), "--json")
            self.assertEqual(code, 0, out + err)
            rows = {(r["kind"], r["package"]): r for r in json.loads(out)["rows"]}
            self.assertEqual(rows[("disabled", WELLBEING)]["blocked"], "kept on: found by bisect")
            self.assertEqual(rows[("silenced", GMAIL)]["blocked"], "kept on: found by bisect")
            self.assertIsNone(rows[("disabled", TURBO)]["blocked"])
            self.assertIsNone(rows[("silenced", WELLBEING)]["blocked"])  # kept only as a disabled app
            code, out, err = run(device, "import", str(path))
            self.assertIn(f"BLOCKED {WELLBEING}: kept on: found by bisect", out)
            self.assertNotIn(f"cleanyourphone disable {WELLBEING}", out)


if __name__ == "__main__":
    unittest.main()
