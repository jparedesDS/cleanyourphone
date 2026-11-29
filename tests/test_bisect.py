"""`cleanyourphone bisect`: a guided halving search over the changes this tool made.

Runs the real CLI against the fake ADB transport. The test plays the person: an app is "the
culprit", and the answer after each step is `fixed` when the culprit is currently undone on the
fake phone, `still-broken` otherwise.
"""

from __future__ import annotations

import importlib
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
import checks  # noqa: E402
import test_silence as ts  # noqa: E402
import test_simulation as sim  # noqa: E402

DISABLE = [
    "com.google.android.apps.wellbeing",
    "com.google.android.feedback",
    "com.google.android.apps.turbo",
    "com.google.android.apps.photos",
    "com.google.android.apps.maps",
]
SILENCE = [
    "com.google.android.gm",
    "com.google.android.youtube",
    "com.google.android.keep",
]
OLD_SESSION = "2026-01-01T00:00:00+00:00"


def suspects(count):
    """`count` suspects in journal order (disabled first, then silenced), mixing both kinds."""
    disabled = DISABLE[: max(1, count - len(SILENCE)) if count > 1 else 1]
    silenced = SILENCE[: count - len(disabled)]
    return [("disabled", p) for p in disabled] + [("silenced", p) for p in silenced]


def make_changes(device, items, backup_of=None):
    """Back up, then record `items` as changes this tool made (phone state and journal)."""
    ts.backup(device)
    _, meta = adb.latest_backup(device.serial)
    applied = adb.load_applied(device.serial)
    for kind, package in items:
        record = {"at": "2026-11-29T10:00:00+00:00", "why": "test",
                  "backup": (backup_of or {}).get(package, meta["timestamp"])}
        if kind == "disabled":
            device.enabled.discard(package)
            device.disabled.add(package)
            applied.setdefault("packages", {})[package] = {**record, "profile": ""}
        else:
            device.notifications[package] = False
            applied.setdefault("silenced", {})[package] = record
    adb.save_applied(device.serial, applied)


def is_undone(device, item):
    kind, package = item
    if kind == "disabled":
        return package in device.enabled
    return device.notifications.get(package) is True


def bisect(device, *args):
    code, out, err = sim.run_cli(device, "bisect", *args, "--json")
    data = json.loads(out) if code == 0 else None
    return code, data, out, err


def as_items(rows):
    return [(row["kind"], row["package"]) for row in rows]


class SearchTests(unittest.TestCase):
    def drive(self, device, items, culprit):
        code, data, out, err = bisect(device, "start")
        self.assertEqual(code, 0, out + err)
        answers = 0
        while data["state"] == "testing":
            testing = as_items(data["testing"])
            # Exactly the apps under test are undone; every other suspect is still changed.
            self.assertEqual([i for i in items if is_undone(device, i)], testing)
            self.assertEqual(data["steps_left"], bisect_search.tests_for(data["remaining"]))
            answer = "fixed" if culprit and is_undone(device, culprit) else "still-broken"
            code, data, out, err = bisect(device, answer)
            self.assertEqual(code, 0, out + err)
            answers += 1
            self.assertLessEqual(answers, bisect_search.tests_for(len(items)) + 1)
        return data

    def test_every_culprit_position_is_found(self):
        for count in (1, 2, 5, 8):
            items = suspects(count)
            self.assertEqual(len(items), count)
            for position in range(count):
                culprit = items[position]
                with self.subTest(count=count, culprit=culprit), sim.simulated(ts.pixel(), backup=False) as device:
                    make_changes(device, items)
                    data = self.drive(device, items, culprit)
                    self.assertEqual(data["state"], "found")
                    self.assertEqual((data["culprit"]["kind"], data["culprit"]["package"]), culprit)
                    self.assertTrue(data["culprit"]["name"])
                    self.assertEqual(data["testing"], [])
                    # The culprit stays undone; every other suspect is changed again.
                    self.assertEqual([i for i in items if is_undone(device, i)], [culprit])
                    applied = adb.load_applied(device.serial)
                    section = "packages" if culprit[0] == "disabled" else "silenced"
                    self.assertNotIn(culprit[1], applied[section])
                    self.assertEqual(applied["kept"][culprit[1]]["reason"], "found by bisect")
                    self.assertIn("at", applied["kept"][culprit[1]])
                    for kind, package in items:
                        if (kind, package) != culprit:
                            other = "packages" if kind == "disabled" else "silenced"
                            self.assertIn(package, applied[other])

    def test_not_caused_puts_everything_back(self):
        items = suspects(5)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            before = adb.load_applied(device.serial)
            data = self.drive(device, items, None)
            self.assertEqual(data["state"], "not_caused")
            self.assertIsNone(data["culprit"])
            self.assertEqual([i for i in items if is_undone(device, i)], [])
            after = adb.load_applied(device.serial)
            self.assertEqual(sorted(after["packages"]), sorted(before["packages"]))
            self.assertEqual(sorted(after["silenced"]), sorted(before["silenced"]))
            self.assertNotIn("kept", after)
            code, out, err = sim.run_cli(device, "bisect", "status")
            self.assertIn("not caused by the changes CleanYourPhone made", out)

    def test_abort_midway_restores_the_pre_search_state(self):
        items = suspects(8)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            before = adb.load_applied(device.serial)
            self.assertEqual(bisect(device, "start")[0], 0)
            code, data, out, err = bisect(device, "fixed")
            self.assertEqual(data["state"], "testing")
            self.assertTrue(any(is_undone(device, i) for i in items))
            code, data, out, err = bisect(device, "abort")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(data["state"], "aborted")
            self.assertEqual([i for i in items if is_undone(device, i)], [])
            after = adb.load_applied(device.serial)
            self.assertEqual(after["packages"].keys(), before["packages"].keys())
            self.assertEqual(after["silenced"].keys(), before["silenced"].keys())
            # Journal baselines are kept: re-applying does not move an entry to a new session.
            for package, record in before["packages"].items():
                self.assertEqual(after["packages"][package]["backup"], record["backup"])
            # A new search can start after an aborted one.
            self.assertEqual(bisect(device, "start")[0], 0)

    def test_restore_mid_search_restores_everything_and_ends_the_search(self):
        items = suspects(5)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            # Undoing for a test keeps the journal entries: restore still knows every change.
            applied = adb.load_applied(device.serial)
            self.assertEqual(len(applied["packages"]) + len(applied["silenced"]), len(items))
            code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            self.assertIn("search for what broke was stopped", out)
            self.assertEqual([i for i in items if not is_undone(device, i)], [])
            applied = adb.load_applied(device.serial)
            self.assertEqual(applied["packages"], {})
            self.assertEqual(applied["silenced"], {})
            code, data, out, err = bisect(device, "status")
            self.assertEqual(data["state"], "aborted")
            self.assertEqual(data["testing"], [])
            code, out, err = sim.run_cli(device, "bisect", "fixed")
            self.assertEqual(code, 2)
            self.assertIn("no search in progress", err)

    def test_state_survives_a_new_process(self):
        items = suspects(5)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            code, first, out, err = bisect(device, "start")
            raw = json.loads(bisect_search.state_path().read_text(encoding="utf-8"))
            key = adb.device_key(device.serial)
            self.assertEqual(list(raw["devices"]), [key])
            self.assertNotIn(device.serial, json.dumps(raw))
            self.assertEqual(raw["devices"][key]["state"], "testing")
            # A new process: no cached device keys, a fresh module.
            adb.forget_device_keys()
            importlib.reload(bisect_search)
            code, again, out, err = bisect(device, "status")
            self.assertEqual(again, first)
            code, out, err = sim.run_cli(device, "bisect", "status")
            self.assertIn("bisect still-broken", out)
            self.assertIn("bisect fixed", out)
            data = self.drive_from(device, items, items[3], again)
            self.assertEqual((data["culprit"]["kind"], data["culprit"]["package"]), items[3])

    def drive_from(self, device, items, culprit, data):
        while data["state"] == "testing":
            answer = "fixed" if is_undone(device, culprit) else "still-broken"
            code, data, out, err = bisect(device, answer)
            self.assertEqual(code, 0, out + err)
        return data

    def test_last_session_keeps_only_the_newest_backup(self):
        items = suspects(5)
        older = {package: OLD_SESSION for _, package in items[:3]}
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items, backup_of=older)
            code, data, out, err = bisect(device, "start", "--last-session")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(data["remaining"], 2)
            self.assertEqual(as_items(data["testing"]), [items[3]])
            self.assertTrue(all(not is_undone(device, i) for i in items[:3]))
            self.assertEqual(bisect(device, "abort")[0], 0)
            code, data, out, err = bisect(device, "start")
            self.assertEqual(data["remaining"], 5)

    def test_missing_package_after_an_update_is_skipped(self):
        items = suspects(5)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            gone = items[0][1]
            device.disabled.discard(gone)  # removed by an OTA
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {gone}: not installed", out)
            self.assertIn("Checking 4 change(s)", out)
            # One under test disappears mid-search: skipped, the search goes on.
            code, data, out, err = bisect(device, "status")
            second = data["testing"][-1]["package"]
            device.enabled.discard(second)
            device.disabled.discard(second)
            device.notifications.pop(second, None)
            code, data, out, err = bisect(device, "still-broken")
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {second}: not installed", err)
            self.assertEqual(data["state"], "testing")

    def test_doctor_says_a_search_is_in_progress(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, suspects(5))
            code, out, err = sim.run_cli(device, "doctor")
            self.assertNotIn("Bisect", out)
            self.assertEqual(bisect(device, "start")[0], 0)
            code, out, err = sim.run_cli(device, "doctor")
            self.assertEqual(code, 0, out + err)
            self.assertIn("Bisect ...... in progress (5 change(s) still suspect", out)
            self.assertIn("bisect status", out)
            self.assertIn("WARNING: A search for what broke is in progress", out)

    def test_json_shape(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            code, data, out, err = bisect(device, "status")
            self.assertEqual(data, {"state": "idle", "testing": [], "remaining": 0, "steps_left": 0, "culprit": None})
            make_changes(device, suspects(8))
            code, data, out, err = bisect(device, "start")
            self.assertEqual(set(data), {"state", "testing", "remaining", "steps_left", "culprit"})
            self.assertEqual(data["state"], "testing")
            self.assertEqual(data["remaining"], 8)
            self.assertEqual(data["steps_left"], 3)
            self.assertIsNone(data["culprit"])
            self.assertEqual(len(data["testing"]), 4)
            for row in data["testing"]:
                self.assertEqual(set(row), {"kind", "package"})
                self.assertIn(row["kind"], ("disabled", "silenced"))
            # JSON mode keeps progress lines off stdout.
            self.assertNotIn("ENABLED", out)
            self.assertIn("ENABLED", err)

    def test_plain_words_name_the_app_and_both_answers(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, suspects(5))
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 0, out + err)
            self.assertIn("This takes about 3 test(s)", out)
            self.assertIn("Digital Wellbeing (com.google.android.apps.wellbeing): it is turned back on", out)
            self.assertIn("Does it still fail?", out)
            self.assertIn("If it still fails:  cleanyourphone bisect still-broken", out)
            self.assertIn("If it works now:    cleanyourphone bisect fixed", out)


class GuardTests(unittest.TestCase):
    def test_start_refuses_without_suspects(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            ts.backup(device)
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 2)
            self.assertIn("nothing to check", err)
            self.assertFalse(bisect_search.state_path().exists())

    def test_start_refuses_while_a_search_is_in_progress(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, suspects(5))
            self.assertEqual(bisect(device, "start")[0], 0)
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 2)
            self.assertIn("already in progress", err)

    def test_answers_need_a_search(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            for answer in ("fixed", "still-broken"):
                code, out, err = sim.run_cli(device, "bisect", answer)
                self.assertEqual(code, 2)
                self.assertIn("no search in progress", err)
            code, out, err = sim.run_cli(device, "bisect", "abort")
            self.assertEqual(code, 0)

    def test_needs_a_backup_for_this_build(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, suspects(2))
            device.props["ro.build.fingerprint"] = "google/shiba/shiba:16/NEWER/1:user/release-keys"
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 2)
            self.assertIn("different build", err)
            self.assertFalse(any(is_undone(device, i) for i in suspects(2)))

    def test_at_most_five_changes_per_batch_with_a_check_after_each(self):
        items = suspects(8)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            # still-broken: re-apply 4, undo 2 -> 6 changes -> two batches, two checks.
            with mock.patch.object(checks, "verify_checks", wraps=checks.verify_checks) as spy:
                code, data, out, err = bisect(device, "still-broken")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(spy.call_count, 2)

    def test_failed_check_stops_with_the_state_saved(self):
        items = suspects(8)
        failing = [{"check": "Home", "status": "FAIL", "detail": "no enabled Home app"}]
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            code, start, out, err = bisect(device, "start")
            with mock.patch.object(checks, "verify_checks", return_value=failing):
                code, out, err = sim.run_cli(device, "bisect", "still-broken")
            self.assertEqual(code, 2)
            self.assertIn("phone check failed", err)
            entry = bisect_search.load_search(device.serial)
            self.assertEqual(entry["state"], "testing")
            # The saved record matches the phone exactly.
            undone = [(i["kind"], i["package"]) for i in entry["undone"]]
            self.assertEqual(sorted(i for i in items if is_undone(device, i)), sorted(undone))
            # The answer was not taken: the same test is still shown, and abort puts everything back.
            self.assertEqual(bisect(device, "status")[1], start)
            code, data, out, err = bisect(device, "abort")
            self.assertEqual(code, 0, out + err)
            self.assertEqual([i for i in items if is_undone(device, i)], [])


if __name__ == "__main__":
    unittest.main()
