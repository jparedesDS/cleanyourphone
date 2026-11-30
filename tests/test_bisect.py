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
import catalog  # noqa: E402
import checks  # noqa: E402
import protected  # noqa: E402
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
# Worst case number of answers, counted by hand: ceil(log2(n)) + 1, and 1 for a single suspect.
WORST = {1: 1, 2: 2, 3: 3, 5: 4, 8: 4}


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
        self.assertEqual(data["steps_left"], WORST[len(items)])
        answers, previous = 0, data["steps_left"] + 1
        while data["state"] == "testing":
            testing = as_items(data["testing"])
            # Exactly the apps under test are undone; every other suspect is still changed.
            self.assertEqual([i for i in items if is_undone(device, i)], testing)
            self.assertLess(data["steps_left"], previous)
            previous = data["steps_left"]
            answer = "fixed" if culprit and is_undone(device, culprit) else "still-broken"
            code, data, out, err = bisect(device, answer)
            self.assertEqual(code, 0, out + err)
            answers += 1
            self.assertLessEqual(answers, WORST[len(items)])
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
            # The test no longer changed what it said it changed: unsure, never a culprit.
            self.assertEqual(data["state"], "unsure")
            self.assertIsNone(data["culprit"])
            self.assertEqual(data["dropped"]["package"], second)

    def test_doctor_says_a_search_is_in_progress(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, suspects(5))
            code, out, err = sim.run_cli(device, "doctor")
            self.assertNotIn("Bisect", out)
            self.assertEqual(bisect(device, "start")[0], 0)
            code, out, err = sim.run_cli(device, "doctor")
            self.assertEqual(code, 0, out + err)
            self.assertIn("Bisect ...... in progress (5 change(s) still suspect, up to 4 test(s) left)", out)
            self.assertIn("bisect status", out)
            self.assertIn("WARNING: A search for what broke is in progress", out)

    def test_json_shape(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            code, data, out, err = bisect(device, "status")
            self.assertEqual(data, {"state": "idle", "testing": [], "remaining": 0, "steps_left": 0, "culprit": None,
                                    "pending": None, "together": [], "dropped": None})
            make_changes(device, suspects(8))
            code, data, out, err = bisect(device, "start")
            self.assertEqual(set(data), {"state", "testing", "remaining", "steps_left", "culprit", "pending", "together",
                                         "dropped"})
            self.assertIsNone(data["dropped"])
            self.assertEqual(data["state"], "testing")
            self.assertEqual(data["remaining"], 8)
            self.assertEqual(data["steps_left"], 4)
            self.assertIsNone(data["culprit"])
            self.assertIsNone(data["pending"])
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
            self.assertIn("This takes up to 4 test(s)", out)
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
            # The answer was not taken: the same test is shown, with the unfinished step reported.
            status = bisect(device, "status")[1]
            self.assertEqual(status["pending"], "still-broken")
            self.assertEqual({**status, "pending": None}, start)
            message = "the last step did not finish; run `cleanyourphone bisect still-broken` again"
            self.assertIn(message, sim.run_cli(device, "bisect", "status")[1])
            self.assertIn(message, sim.run_cli(device, "doctor")[1])
            # A different answer is refused; the same answer finishes the step.
            code, out, err = sim.run_cli(device, "bisect", "fixed")
            self.assertEqual(code, 2)
            self.assertIn(message, err)
            code, data, out, err = bisect(device, "still-broken")
            self.assertEqual(code, 0, out + err)
            self.assertIsNone(data["pending"])
            self.assertEqual(as_items(data["testing"]), items[4:6])
            self.assertEqual([i for i in items if is_undone(device, i)], items[4:6])
            code, data, out, err = bisect(device, "abort")
            self.assertEqual(code, 0, out + err)
            self.assertEqual([i for i in items if is_undone(device, i)], [])


class ResumeAndHonestyTests(unittest.TestCase):
    """Fix round 1: unfinished steps, drift after a kill, honest results and skips."""

    def test_worst_case_counts(self):
        self.assertEqual({n: bisect_search.tests_for(n) for n in WORST}, WORST)
        self.assertEqual(bisect_search.tests_for(0), 0)
        self.assertEqual(bisect_search.tests_for(4), 3)

    def test_kill_between_a_change_and_the_save_then_abort_restores(self):
        items = suspects(5)
        real_undo = bisect_search.Phone.undo

        def killed(ph, item):
            real_undo(ph, item)
            raise KeyboardInterrupt  # the process dies before the change is saved

        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            with mock.patch.object(bisect_search.Phone, "undo", killed):
                code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 130)
            entry = bisect_search.load_search(device.serial)
            self.assertEqual(entry["undone"], [])  # the file missed the change
            self.assertEqual([i for i in items if is_undone(device, i)], [items[0]])  # the phone did not
            self.assertEqual(bisect(device, "status")[1]["pending"], "start")
            code, data, out, err = bisect(device, "abort")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(data["state"], "aborted")
            self.assertEqual([i for i in items if is_undone(device, i)], [])

    def test_kill_after_a_started_step_resumes_with_the_same_command(self):
        items = suspects(5)
        real_undo = bisect_search.Phone.undo
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)

            def killed(ph, item):
                real_undo(ph, item)
                raise KeyboardInterrupt

            with mock.patch.object(bisect_search.Phone, "undo", killed):
                self.assertEqual(sim.run_cli(device, "bisect", "start")[0], 130)
            code, data, out, err = bisect(device, "start")
            self.assertEqual(code, 0, out + err)
            self.assertIsNone(data["pending"])
            self.assertEqual([i for i in items if is_undone(device, i)], items[:3])

    def test_kill_after_the_journal_move_still_reports_found(self):
        items = suspects(1)
        real_keep = bisect_search.keep_culprit

        def killed(ph, culprit):
            real_keep(ph, culprit)
            raise KeyboardInterrupt  # dies before the `found` state is saved

        for then in ("fixed", "abort"):
            with self.subTest(then=then), sim.simulated(ts.pixel(), backup=False) as device:
                make_changes(device, items)
                self.assertEqual(bisect(device, "start")[0], 0)
                with mock.patch.object(bisect_search, "keep_culprit", killed):
                    self.assertEqual(sim.run_cli(device, "bisect", "fixed")[0], 130)
                status = bisect(device, "status")[1]
                self.assertEqual((status["state"], status["pending"]), ("testing", "fixed"))
                code, data, out, err = bisect(device, then)
                self.assertEqual(code, 0, out + err)
                applied = adb.load_applied(device.serial)
                package = items[0][1]
                if then == "fixed":
                    self.assertEqual(data["state"], "found")
                    self.assertEqual(data["culprit"]["package"], package)
                    self.assertTrue(is_undone(device, items[0]))
                    self.assertNotIn(package, applied["packages"])
                    self.assertEqual(applied["kept"][package]["reason"], "found by bisect")
                else:
                    # Abort puts the culprit back, with its original journal entry.
                    self.assertEqual(data["state"], "aborted")
                    self.assertFalse(is_undone(device, items[0]))
                    self.assertEqual(applied["packages"][package]["why"], "test")
                    self.assertNotIn(package, applied.get("kept", {}))

    def test_not_caused_after_a_fixed_answer_says_they_may_work_together(self):
        items = suspects(5)[:4]  # 2 disabled, 2 silenced
        pair = items[:2]  # the problem goes away only when both are undone
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            code, data, out, err = bisect(device, "start")
            while data["state"] == "testing":
                answer = "fixed" if all(is_undone(device, i) for i in pair) else "still-broken"
                code, data, out, err = bisect(device, answer)
                self.assertEqual(code, 0, out + err)
            self.assertEqual(data["state"], "not_caused")
            self.assertEqual(as_items(data["together"]), pair)
            self.assertEqual([i for i in items if is_undone(device, i)], [])
            code, out, err = sim.run_cli(device, "bisect", "status")
            self.assertIn("Undoing these apps together made it work, but no single one did; they may work together", out)
            self.assertIn("Digital Wellbeing (com.google.android.apps.wellbeing)", out)
            self.assertIn(pair[1][1], out)

    def test_abort_skips_a_refused_reapply_and_continues(self):
        items = suspects(5)
        refused = items[0][1]
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            import profiles
            with mock.patch.object(profiles, "never_for_phone", return_value={refused}):
                code, out, err = sim.run_cli(device, "bisect", "abort")
            # Now never-touch: dropped from the search and left on, never re-applied.
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {refused}: now protected (the matching profile marks it as never-touch); "
                          f"leave it on; `cleanyourphone enable {refused}` clears the record", out)
            self.assertNotIn("bisect abort", out + err)
            self.assertEqual([i for i in items if is_undone(device, i)], [items[0]])
            self.assertEqual(bisect(device, "status")[1]["state"], "aborted")

    def test_abort_skips_a_reapply_the_phone_refuses_and_continues(self):
        items = suspects(5)
        refused = items[0][1]
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            real = bisect_search.phone.disable_one

            def disable_one(serial, package, *args, **kwargs):
                if package == refused:
                    raise SystemExit(2)  # e.g. pm disable-user refused by the phone
                return real(serial, package, *args, **kwargs)

            with mock.patch.object(bisect_search.phone, "disable_one", side_effect=disable_one):
                code, out, err = sim.run_cli(device, "bisect", "abort")
            self.assertEqual(code, 2)
            self.assertIn(f"SKIP {refused}: it could not be changed again", out)
            self.assertIn("cleanyourphone restore", out)
            self.assertIn("still on: ", err)
            self.assertEqual([i for i in items if is_undone(device, i)], [items[0]])
            self.assertEqual(bisect(device, "status")[1]["pending"], "abort")
            code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(bisect(device, "status")[1]["state"], "aborted")

    def test_silence_refused_on_reapply_keeps_the_step_pending(self):
        items = suspects(5)  # T = 2 disabled + gm (silenced)
        gm = SILENCE[0]
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            with mock.patch.object(bisect_search.silence, "silence_one", return_value=False):
                code, out, err = sim.run_cli(device, "bisect", "still-broken")
            self.assertEqual(code, 2)
            self.assertIn(f"SKIP {gm}: its notifications could not be turned off again", out)
            self.assertNotIn(f"SILENCED {gm}", out)
            self.assertIn(f"still on: {catalog.name_for(gm)} ({gm})", err)
            self.assertIn("cleanyourphone restore", err)
            self.assertTrue(device.notifications[gm])
            self.assertEqual(bisect(device, "status")[1]["pending"], "still-broken")
            # Once the phone accepts it, the same answer finishes the step.
            code, data, out, err = bisect(device, "still-broken")
            self.assertEqual(code, 0, out + err)
            self.assertIsNone(data["pending"])
            self.assertFalse(device.notifications[gm])

    def test_unreadable_grant_after_a_refused_silence_is_a_skip(self):
        items = suspects(5)
        gm = SILENCE[0]
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            ph = bisect_search.Phone(device.serial)
            with mock.patch.object(bisect_search.silence, "silence_one", return_value=False), \
                    mock.patch.object(adb, "notification_grant", return_value=None):
                result, out, err = ts.call(ph.reapply, {"kind": "silenced", "package": gm}, {}, "")
            self.assertFalse(result)
            self.assertIn(f"SKIP {gm}: its notifications could not be turned off again", out)

    def drive_to_last_question(self, device, culprit):
        """Answer until the next `fixed` ends the search as `found`."""
        code, data, out, err = bisect(device, "start")
        while not (is_undone(device, culprit) and len(data["testing"]) == 1):
            answer = "fixed" if is_undone(device, culprit) else "still-broken"
            code, data, out, err = bisect(device, answer)
            self.assertEqual(code, 0, out + err)
        return data

    def test_found_step_with_an_app_still_on_is_not_reported_clean(self):
        items = suspects(5)  # 2 disabled, 3 silenced
        culprit = items[0]
        for drifted, patch in ((items[1], ("phone", "disable_one")), (items[2], ("silence", "silence_one"))):
            with self.subTest(drifted=drifted), sim.simulated(ts.pixel(), backup=False) as device:
                make_changes(device, items)
                self.drive_to_last_question(device, culprit)
                # The app comes back on by itself before the last answer; re-applying it then fails.
                kind, package = drifted
                if kind == "disabled":
                    device.disabled.discard(package)
                    device.enabled.add(package)
                else:
                    device.notifications[package] = True
                module = getattr(bisect_search, patch[0])
                with mock.patch.object(module, patch[1], return_value=False):
                    code, out, err = sim.run_cli(device, "bisect", "fixed")
                self.assertEqual(code, 2, out + err)
                self.assertIn("still on: ", err)
                self.assertIn(package, err)
                self.assertIn("try the same answer again", err)
                self.assertNotIn("back in place", out)
                self.assertNotIn("Found it", out)
                status = bisect(device, "status")[1]
                self.assertEqual((status["state"], status["pending"]), ("testing", "fixed"))
                self.assertNotIn("kept", adb.load_applied(device.serial))
                code, data, out, err = bisect(device, "fixed")
                self.assertEqual(code, 0, out + err)
                self.assertEqual(data["state"], "found")
                self.assertEqual([i for i in items if is_undone(device, i)], [culprit])

    def test_found_words_point_to_ads(self):
        items = suspects(1)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            code, out, err = sim.run_cli(device, "bisect", "fixed")
            self.assertEqual(code, 0, out + err)
            self.assertIn("It stays on. CleanYourPhone will not offer it again in `ads`; if you disable it by "
                          "hand later, the problem may come back.", out)

    def test_keep_culprit_without_journal_entry_has_no_null_record(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, suspects(1))
            ph = bisect_search.Phone(device.serial)
            item = {"kind": "silenced", "package": SILENCE[1]}  # not in the journal
            ts.call(bisect_search.keep_culprit, ph, item)
            kept = adb.load_applied(device.serial).get("kept", {}).get(SILENCE[1], {})
            self.assertNotIn("record", kept)

    def test_abort_cleans_a_stale_kept_entry(self):
        items = suspects(1)
        package = items[0][1]
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            applied = adb.load_applied(device.serial)
            # A kept entry without its record while the journal still has the package.
            applied["kept"] = {package: {"at": "x", "reason": "found by bisect", "kind": "disabled"}}
            adb.save_applied(device.serial, applied)
            code, data, out, err = bisect(device, "abort")
            self.assertEqual(code, 0, out + err)
            applied = adb.load_applied(device.serial)
            self.assertNotIn(package, applied.get("kept", {}))
            self.assertIn(package, applied["packages"])
            self.assertFalse(is_undone(device, items[0]))

    def test_restore_after_an_unfinished_found_step_drops_the_kept_entry(self):
        items = suspects(1)
        package = items[0][1]
        real_keep = bisect_search.keep_culprit

        def killed(ph, culprit):
            real_keep(ph, culprit)
            raise KeyboardInterrupt

        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            self.assertEqual(bisect(device, "start")[0], 0)
            with mock.patch.object(bisect_search, "keep_culprit", killed):
                self.assertEqual(sim.run_cli(device, "bisect", "fixed")[0], 130)
            self.assertIn(package, adb.load_applied(device.serial)["kept"])
            code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn(package, adb.load_applied(device.serial).get("kept", {}))
            self.assertEqual(bisect(device, "status")[1]["state"], "aborted")
            self.assertTrue(is_undone(device, items[0]))


UPDATER = "com.android.updater"
WELLBEING = DISABLE[0]


def protected_line_on(package):
    return f"now protected ({protected.reason(package)}); leave it on; `cleanyourphone enable {package}` clears the record"


class UpkeepDuringSearchTests(unittest.TestCase):
    """recheck, doctor and reapply must not mistake apps undone for a test for apps turned back on."""

    def test_apps_under_test_are_not_turned_back_on(self):
        items = suspects(5)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            code, data, out, err = bisect(device, "start")
            self.assertTrue(any(is_undone(device, i) for i in items))
            code, out, err = sim.run_cli(device, "recheck", "--json")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(json.loads(out), {"reenabled": [], "unsilenced": [], "protected_now": [],
                                               "fingerprint_changed": False, "bisect_in_progress": True})
            code, out, err = sim.run_cli(device, "doctor")
            self.assertNotIn("Turned on .", out)
            code, out, err = sim.run_cli(device, "reapply", "--yes")
            self.assertEqual(code, 2, out + err)
            self.assertIn("finish or abort the search first: `cleanyourphone bisect status`", err)
            self.assertTrue(any(is_undone(device, i) for i in items))
            self.assertEqual(bisect(device, "abort")[0], 0)
            code, out, err = sim.run_cli(device, "recheck", "--json")
            self.assertFalse(json.loads(out)["bisect_in_progress"])

    def test_an_app_turned_on_outside_the_test_is_still_reported(self):
        items = suspects(5)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            code, data, out, err = bisect(device, "start")
            outside = next(i for i in items if not is_undone(device, i))
            self.assertEqual(outside[0], "silenced")
            device.notifications[outside[1]] = True  # turned back on by hand, not by the search
            code, out, err = sim.run_cli(device, "recheck", "--json")
            data = json.loads(out)
            self.assertEqual(data["unsilenced"], [outside[1]])
            self.assertEqual(data["reenabled"], [])


class ProtectedSuspectTests(unittest.TestCase):
    def phone_with_updater(self):
        device = ts.pixel()
        device.enabled.add(UPDATER)
        return device

    def test_protected_suspect_is_dropped_at_start(self):
        with sim.simulated(self.phone_with_updater(), backup=False) as device:
            # An older version turned the updater off; an update turned it back on.
            make_changes(device, [("disabled", UPDATER), ("disabled", WELLBEING)])
            device.disabled.discard(UPDATER)
            device.enabled.add(UPDATER)
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {UPDATER}: {protected_line_on(UPDATER)}", out)
            self.assertIn("Checking 1 change(s)", out)
            self.assertNotIn(UPDATER, json.dumps(bisect(device, "status")[1]))
            code, out, err = sim.run_cli(device, "bisect", "abort")
            self.assertEqual(code, 0, out + err)
            self.assertIn(UPDATER, device.enabled)  # never turned off again
            self.assertIn(WELLBEING, device.disabled)
            self.assertNotIn("bisect abort", out + err)

    def test_protected_suspect_still_off_stops_before_any_change(self):
        with sim.simulated(self.phone_with_updater(), backup=False) as device:
            make_changes(device, [("disabled", UPDATER), ("disabled", WELLBEING)])
            before = (set(device.disabled), set(device.enabled))
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 2, out + err)
            self.assertIn("System updater is now protected and still off. Turn it back on first: "
                          f"`cleanyourphone enable {UPDATER}`", err)
            self.assertIn("then run the same command again.", err)
            self.assertNotIn("bisect abort", err)
            self.assertEqual((set(device.disabled), set(device.enabled)), before)
            self.assertIsNone(bisect_search.in_progress(device.serial))
            code, out, err = sim.run_cli(device, "enable", UPDATER)
            self.assertEqual(code, 0, out + err)
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 0, out + err)

    def test_protected_mid_search_is_left_on_and_abort_finishes(self):
        with sim.simulated(self.phone_with_updater(), backup=False) as device:
            make_changes(device, [("disabled", UPDATER), ("disabled", WELLBEING)])
            with mock.patch.dict(protected.EXACT):
                del protected.EXACT[UPDATER]  # an older version: not protected yet
                code, data, out, err = bisect(device, "start")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(as_items(data["testing"]), [("disabled", UPDATER)])
            self.assertIn(UPDATER, device.enabled)
            code, out, err = sim.run_cli(device, "bisect", "abort")
            self.assertNotIn(f"DISABLED {UPDATER}", out)
            self.assertIn(UPDATER, device.enabled)
            self.assertIn(WELLBEING, device.disabled)
            self.assertNotIn("bisect abort", out + err)
            self.assertNotIn("again", err)
            self.assertIn(f"Left on because it is now protected: {UPDATER}", out)
            self.assertEqual(bisect(device, "status")[1]["state"], "aborted")


FEEDBACK = DISABLE[1]


class UnsureTests(unittest.TestCase):
    """A suspect that can no longer be changed mid-search: `unsure`, never a wrong culprit."""

    def unsure_after_updater_turns_protected(self, device):
        """U, W, F; the first test undoes U and W; U is the culprit and turns protected before the
        answer. Without `unsure`, `fixed` would name W, an innocent app."""
        device.enabled.add(UPDATER)
        make_changes(device, [("disabled", UPDATER), ("disabled", WELLBEING), ("disabled", FEEDBACK)])
        with mock.patch.dict(protected.EXACT):
            del protected.EXACT[UPDATER]  # an older version: not protected yet
            code, data, out, err = bisect(device, "start")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(as_items(data["testing"]), [("disabled", UPDATER), ("disabled", WELLBEING)])
        return bisect(device, "fixed")

    def test_suspect_dropped_mid_search_goes_unsure_not_found(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            code, data, out, err = self.unsure_after_updater_turns_protected(device)
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"SKIP {UPDATER}: {protected_line_on(UPDATER)}", err)
            self.assertEqual(data["state"], "unsure")
            self.assertIsNone(data["culprit"])
            self.assertEqual((data["testing"], data["steps_left"], data["pending"]), ([], 0, None))
            self.assertNotIn("kept", adb.load_applied(device.serial))
            self.assertIn(UPDATER, device.enabled)  # left on, never turned off again
            # Answers are refused until the search is restarted or stopped.
            code, out, err = sim.run_cli(device, "bisect", "fixed")
            self.assertEqual(code, 2, out + err)
            self.assertIn("bisect restart", err)
            code, out, err = sim.run_cli(device, "bisect", "start")
            self.assertEqual(code, 2, out + err)
            self.assertIn("bisect restart", err)
            self.assertEqual(bisect(device, "status")[1]["state"], "unsure")
            # The search still counts as in progress for recheck, doctor and reapply.
            self.assertTrue(json.loads(sim.run_cli(device, "recheck", "--json")[1])["bisect_in_progress"])
            self.assertIn("Bisect ...... unsure", sim.run_cli(device, "doctor")[1])

    def test_unsure_names_the_dropped_package(self):
        items = suspects(5)
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            code, data, out, err = bisect(device, "start")
            self.assertEqual(as_items(data["testing"]), items[:3])
            # A suspect still to be tested (not in this half) is removed by an update.
            kind, gone = items[4]
            device.notifications.pop(gone, None)
            device.enabled.discard(gone)
            device.disabled.discard(gone)
            code, data, out, err = bisect(device, "still-broken")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(data["state"], "unsure")
            self.assertEqual(data["dropped"], {"kind": kind, "package": gone, "name": catalog.name_for(gone)})
            code, out, err = sim.run_cli(device, "bisect", "status")
            self.assertEqual(code, 0, out + err)
            self.assertIn(f"Not sure: {catalog.name_for(gone)} ({gone}) can no longer be changed", out)
            self.assertIn("not installed any more", out)
            self.assertIn("cleanyourphone bisect restart", out)
            self.assertIn("cleanyourphone bisect abort", out)
            self.assertNotIn("Found it", out)
            # Abort from `unsure` puts every change back.
            code, data, out, err = bisect(device, "abort")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(data["state"], "aborted")
            self.assertIsNone(data["dropped"])
            self.assertEqual([i for i in items[:4] if is_undone(device, i)], [])

    def test_restart_puts_back_and_starts_without_dropped(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            code, out, err = sim.run_cli(device, "bisect", "restart")
            self.assertEqual(code, 2, out + err)
            self.assertIn("nothing to restart", err)
            code, data, out, err = self.unsure_after_updater_turns_protected(device)
            self.assertEqual(data["state"], "unsure")
            code, data, out, err = bisect(device, "restart")
            self.assertEqual(code, 0, out + err)
            # Abort first: W (undone for the old test) is turned off again, then the new search starts.
            self.assertIn(f"DISABLED {WELLBEING}", err)
            self.assertLess(err.index(f"DISABLED {WELLBEING}"), err.rindex(f"ENABLED {WELLBEING}"))
            self.assertEqual(data["state"], "testing")
            self.assertIsNone(data["dropped"])
            self.assertEqual(data["remaining"], 2)
            self.assertEqual(as_items(data["testing"]), [("disabled", WELLBEING)])
            self.assertIn(UPDATER, device.enabled)  # the dropped app stays on and out of the search
            self.assertIn(FEEDBACK, device.disabled)
            self.assertNotIn(UPDATER, json.dumps(bisect_search.load_search(device.serial)["suspects"]))
            # A search in progress is not restarted.
            code, out, err = sim.run_cli(device, "bisect", "restart")
            self.assertEqual(code, 2, out + err)
            self.assertIn("nothing to restart", err)
            # The new search runs to the end as usual.
            code, data, out, err = bisect(device, "still-broken")
            self.assertEqual(code, 0, out + err)
            code, data, out, err = bisect(device, "fixed")
            self.assertEqual((data["state"], data["culprit"]["package"]), ("found", FEEDBACK))

    def test_restart_with_nothing_left_says_so(self):
        with sim.simulated(ts.pixel(), backup=False) as device:
            code, data, out, err = self.unsure_after_updater_turns_protected(device)
            self.assertEqual(data["state"], "unsure")
            for package in (WELLBEING, FEEDBACK):  # an update removes the other two suspects
                device.enabled.discard(package)
                device.disabled.discard(package)
            code, out, err = sim.run_cli(device, "bisect", "restart")
            self.assertEqual(code, 2, out + err)
            self.assertIn("nothing left to search", err)
            self.assertNotIn("no recorded change", err)

    def test_wave_a_state_file_resumes(self):
        """Review Focus 4: a 0.5.0 state file (no `dropped`, state `testing`) resumes under 0.6.0."""
        items = suspects(5)

        def row(item):
            return {"kind": item[0], "package": item[1]}

        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            # The phone as 0.5.0 left it after `start` then `still-broken`: items[3:] minus one undone.
            for kind, package in items[3:4]:
                device.notifications[package] = True
            old = {
                "state": "testing", "started_at": "2026-11-29T10:05:00+00:00", "last_session": False,
                "suspects": [row(i) for i in items], "remaining": [row(i) for i in items[3:]],
                "testing": [row(items[3])], "undone": [row(items[3])], "step": 2, "pending": None,
                "culprit": None, "together": [], "last_answer": "still-broken",
                "updated_at": "2026-11-29T10:06:00+00:00",
            }
            bisect_search.state_path().parent.mkdir(parents=True, exist_ok=True)
            bisect_search.state_path().write_text(
                json.dumps({"devices": {adb.device_key(device.serial): old}}), encoding="utf-8")
            code, data, out, err = bisect(device, "status")
            self.assertEqual(code, 0, out + err)
            self.assertEqual((data["state"], data["dropped"], data["remaining"]), ("testing", None, 2))
            self.assertEqual(as_items(data["testing"]), [items[3]])
            code, out, err = sim.run_cli(device, "bisect", "status")
            self.assertIn("Test 2.", out)
            data = SearchTests.drive_from(self, device, items, items[4], data)
            self.assertEqual((data["state"], data["culprit"]["package"]), ("found", items[4][1]))
            self.assertEqual([i for i in items if is_undone(device, i)], [items[4]])


class VerifyDuringSearchTests(unittest.TestCase):
    def test_verify_during_search_does_not_report_search_undone_as_turned_on(self):
        items = suspects(8)  # 5 disabled, 3 silenced; the first test undoes 4 disabled
        note = "NOTE: a search for what broke is in progress (cleanyourphone bisect status)"
        with sim.simulated(ts.pixel(), backup=False) as device:
            make_changes(device, items)
            code, out, err = sim.run_cli(device, "verify")
            self.assertNotIn(note, out + err)
            code, data, out, err = bisect(device, "start")
            self.assertEqual(len([i for i in items if i[0] == "disabled" and is_undone(device, i)]), 4)
            code, out, err = sim.run_cli(device, "verify")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn("re-enabled", out)
            self.assertIn(note, out)
            code, out, err = sim.run_cli(device, "--json", "verify")
            self.assertEqual(code, 0, out + err)
            row = next(r for r in json.loads(out) if r["check"] == "Recorded changes")
            self.assertEqual(row["status"], "PASS")
            self.assertIn(note, err)
            # An app turned back on by hand, outside the test, is still reported.
            outside = DISABLE[4]
            device.disabled.discard(outside)
            device.enabled.add(outside)
            code, out, err = sim.run_cli(device, "--json", "verify")
            row = next(r for r in json.loads(out) if r["check"] == "Recorded changes")
            self.assertEqual(row["status"], "WARN")
            self.assertEqual(row["detail"], f"re-enabled since the change (OTA?): {outside}")


class NamesTests(unittest.TestCase):
    def test_never_a_protected_label(self):
        catalog.clear_name_cache()
        self.addCleanup(catalog.clear_name_cache)
        fake = [{"id": "x", "never": [{"package": "com.example.a", "why": "Protected by CleanYourPhone: Foo"}],
                 "ask": [{"package": "com.example.b", "name": "Bee", "why": "Bee app: does things"},
                         {"package": "com.example.c", "why": "Sea app: does things"}]}]
        with mock.patch.object(bisect_search.profiles, "load_profiles", return_value=fake):
            names = bisect_search.Names()
            self.assertEqual(names("com.example.a"), "com.example.a")
            self.assertEqual(names("com.example.b"), "Bee")
            self.assertEqual(names("com.example.c"), "Sea app")
            self.assertEqual(names("com.miui.msa.global"), "MIUI System Ads (MSA)")


if __name__ == "__main__":
    unittest.main()
