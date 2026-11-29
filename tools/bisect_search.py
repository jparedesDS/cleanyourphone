"""`cleanyourphone bisect`: find which change broke something, without undoing everything.

A guided halving search over the changes this tool made (disabled apps and silenced apps). Each
step undoes half of the remaining suspects for a test (`pm enable` / `pm grant`, not recorded in the
journal), keeps the others changed, and asks the person whether the problem is still there.

The module is named `bisect_search` and not `bisect`: `tools/` is the first entry on `sys.path`
when the CLI runs as `python tools/phone.py`, and a `tools/bisect.py` would shadow the standard
library `bisect` that `random` (and so `tempfile`) imports.

Rules:
- The journal (`applied.json`) stays the truth for undo. Undoing a suspect for a test keeps its
  journal entry; re-applying uses `disable_one(..., journal_baseline=True)` or `silence_one` (whose
  journal entry is its baseline). Only `found` moves the culprit from `packages`/`silenced` to
  `applied["kept"]`. `restore` works at any point and marks a search in progress `aborted`.
- Every write step needs a backup for this build, re-reads the role holders, changes at most five
  apps per batch and verifies after each batch. A verify failure stops with the state saved (exit 2).
- State: `bisect.json` next to `applied.json` (`STATE_DIR`), `{"devices": {device_key: {...}}}`.
"""

from __future__ import annotations

import argparse
import contextlib
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:  # imported as tools.bisect_search
    from . import adb, catalog, checks, phone, profiles, silence, ui
except ImportError:  # run from tools/
    import adb  # type: ignore
    import catalog  # type: ignore
    import checks  # type: ignore
    import phone  # type: ignore
    import profiles  # type: ignore
    import silence  # type: ignore
    import ui  # type: ignore

KINDS = ("disabled", "silenced")
JOURNAL_SECTION = {"disabled": "packages", "silenced": "silenced"}
BATCH = 5
TERMINAL = ("found", "not_caused", "aborted")


def state_path() -> Path:
    """`STATE_DIR / "bisect.json"`: always next to the undo journal."""
    return adb.APPLIED_PATH.parent / "bisect.json"


# --- state file ------------------------------------------------------------------------------


def _load_devices() -> Dict[str, Any]:
    path = state_path()
    data = adb.read_json(path, {}, strict=True)
    if not isinstance(data, dict):
        raise adb.StateError(f"state file {path} is corrupt: expected a JSON object")
    devices = data.get("devices", {})
    if not isinstance(devices, dict):
        raise adb.StateError(f"state file {path} is corrupt: 'devices' must be an object")
    return devices


def load_search(serial: str) -> Optional[Dict[str, Any]]:
    entry = _load_devices().get(adb.device_key(serial))
    if entry is None:
        return None
    if not isinstance(entry, dict) or entry.get("state") not in ("testing",) + TERMINAL:
        raise adb.StateError(f"state file {state_path()} is corrupt: the search for this phone is unreadable")
    return entry


def save_search(serial: str, entry: Dict[str, Any]) -> None:
    devices = _load_devices()
    entry["updated_at"] = adb.now()
    devices[adb.device_key(serial)] = entry
    adb.write_json(state_path(), {"devices": devices})


def in_progress(serial: str) -> Optional[Dict[str, Any]]:
    entry = load_search(serial)
    return entry if entry and entry.get("state") == "testing" else None


def end_by_restore(serial: str) -> None:
    """`restore` put everything back: a search in progress is over (state `aborted`)."""
    try:
        entry = in_progress(serial)
    except (adb.AdbError, adb.StateError):
        return
    if entry:
        entry["state"] = "aborted"
        entry["ended_by"] = "restore"
        entry["testing"] = []
        entry["undone"] = []
        save_search(serial, entry)
        print("NOTE: the search for what broke was stopped; restore put everything back.")


def doctor_line(serial: str) -> Optional[str]:
    entry = in_progress(serial)
    if not entry:
        return None
    return (
        f"in progress ({len(entry['remaining'])} change(s) still suspect, about "
        f"{steps_left(entry)} test(s) left). Next: cleanyourphone bisect status"
    )


# --- the search (pure) -----------------------------------------------------------------------


def _key(item: Dict[str, str]) -> Tuple[str, str]:
    return item["kind"], item["package"]


def _same(a: List[Dict[str, str]], b: List[Dict[str, str]]) -> bool:
    return [_key(x) for x in a] == [_key(x) for x in b]


def _without(items: List[Dict[str, str]], drop: List[Dict[str, str]]) -> List[Dict[str, str]]:
    gone = {_key(item) for item in drop}
    return [item for item in items if _key(item) not in gone]


def half(remaining: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """T = the first ceil(|S|/2) suspects."""
    return list(remaining[: math.ceil(len(remaining) / 2)])


def tests_for(count: int) -> int:
    """ceil(log2(n)); a single suspect still needs one test."""
    return max(1, math.ceil(math.log2(count))) if count > 0 else 0


def steps_left(entry: Optional[Dict[str, Any]]) -> int:
    if not entry or entry.get("state") != "testing":
        return 0
    return tests_for(len(entry["remaining"]))


def advance(remaining: List[Dict[str, str]], testing: List[Dict[str, str]], fixed: bool):
    """Return (state, remaining, testing, culprit) after one answer."""
    left = list(testing) if fixed else _without(remaining, testing)
    if not left:
        return "not_caused", [], [], None
    if fixed and len(left) == 1:
        return "found", left, [], left[0]
    return "testing", left, half(left), None


def suspects_from(applied: Dict[str, Any], last_session: bool) -> List[Dict[str, str]]:
    found: List[Tuple[Dict[str, str], str]] = []
    for kind in KINDS:
        for package, record in (applied.get(JOURNAL_SECTION[kind]) or {}).items():
            backup = str(record.get("backup", "")) if isinstance(record, dict) else ""
            found.append(({"kind": kind, "package": package}, backup))
    if last_session and found:
        newest = max(backup for _, backup in found)
        found = [item for item in found if item[1] == newest]
    return [item for item, _ in found]


# --- names and words -------------------------------------------------------------------------


class Names:
    """Plain names: the ads catalog first, then a matching profile, else the package."""

    def __init__(self, probe: Optional[Dict[str, Any]] = None):
        self.probe = probe or {}
        self._table: Optional[Dict[str, str]] = None

    def _load(self) -> Dict[str, str]:
        table: Dict[str, str] = {}
        try:
            loaded = profiles.load_profiles()
        except (OSError, ValueError):
            loaded = []
        # Profiles of other phones first, so the matching profile's words win.
        loaded.sort(key=lambda p: bool(self.probe) and profiles.profile_matches(p, self.probe))
        for profile in loaded:
            for section in ("disable", "ask", "never"):
                for item in profile.get(section, []) or []:
                    if not isinstance(item, dict) or not item.get("package"):
                        continue
                    text = str(item.get("name") or str(item.get("why", "")).split(":")[0]).strip()
                    if text:
                        table[str(item["package"])] = text
        try:
            for entry in catalog.load_ads().get("entries", []):
                name = entry.get("name")
                text = name.get("en") if isinstance(name, dict) else name
                if entry.get("package") and text:
                    table[str(entry["package"])] = str(text)
        except (ValueError, AttributeError):
            pass
        return table

    def __call__(self, package: str) -> str:
        if self._table is None:
            self._table = self._load()
        return self._table.get(package, package)


def _label(item: Dict[str, str], names: Names) -> str:
    name = names(item["package"])
    return name if name == item["package"] else f"{name} ({item['package']})"


def _what(item: Dict[str, str]) -> str:
    if item["kind"] == "silenced":
        return "its notifications are back on (they were silenced)"
    return "it is turned back on (it was disabled)"


def view(entry: Optional[Dict[str, Any]], names: Names) -> Dict[str, Any]:
    """The shared JSON shape for `bisect <sub> --json`."""
    if not entry:
        return {"state": "idle", "testing": [], "remaining": 0, "steps_left": 0, "culprit": None}
    state = entry["state"]
    culprit = entry.get("culprit") if state == "found" else None
    return {
        "state": state,
        "testing": [{"kind": i["kind"], "package": i["package"]} for i in entry.get("testing", [])]
        if state == "testing" else [],
        "remaining": len(entry.get("remaining", [])) if state in ("testing", "found") else 0,
        "steps_left": steps_left(entry),
        "culprit": {"kind": culprit["kind"], "package": culprit["package"], "name": names(culprit["package"])}
        if culprit else None,
    }


def describe(entry: Optional[Dict[str, Any]], names: Names) -> str:
    """Plain words for the agent to relay."""
    if not entry:
        return (
            "No search in progress on this phone.\n"
            "If something stopped working after the cleanup, run: cleanyourphone bisect start"
        )
    state = entry["state"]
    if state == "found":
        culprit = entry["culprit"]
        kind = "turning off its notifications" if culprit["kind"] == "silenced" else "turning it off"
        return (
            f"Found it: {_label(culprit, names)}. The problem came from {kind}.\n"
            "It stays on. Every other change is back in place. CleanYourPhone will not change it again\n"
            "on its own; it is noted as kept (\"found by bisect\")."
        )
    if state == "not_caused":
        return (
            "The problem is not caused by the changes CleanYourPhone made: it still happened with all\n"
            "of them undone. Every change is back in place. Look for another cause (an update, a\n"
            "setting, the app itself)."
        )
    if state == "aborted":
        if entry.get("ended_by") == "restore":
            return "The search was stopped: `restore` put everything back as before the cleanup."
        return "The search was stopped. Every change is back in place, as before the search."
    lines = [
        f"Test {entry.get('step', 1)}. {len(entry['remaining'])} change(s) are still suspect; "
        f"about {steps_left(entry)} test(s) left, counting this one.",
        "For this test:",
    ]
    for item in entry["testing"]:
        lines.append(f"  - {_label(item, names)}: {_what(item)}")
    lines += [
        "",
        'Ask the person: "Please try again the thing that was not working. Does it still fail?"',
        "  If it still fails:  cleanyourphone bisect still-broken",
        "  If it works now:    cleanyourphone bisect fixed",
        "To stop and put everything back as before the search: cleanyourphone bisect abort",
    ]
    return "\n".join(lines)


# --- phone changes ---------------------------------------------------------------------------


class Phone:
    """The guards and writes of one command: backup, roles, never list, alarm apps."""

    def __init__(self, serial: str):
        self.serial = serial
        self.probe = phone.guard_writable(serial)
        _, self.meta = phone.require_backup(serial, self.probe)
        self.never = profiles.never_for_phone(self.probe)
        self.applied = phone.load_applied(serial)
        self.names = Names(self.probe)
        self._alarms = None

    def installed(self) -> set:
        return adb.package_set(self.serial, "-e") | adb.package_set(self.serial, "-d")

    def alarms(self):
        if self._alarms is None:
            self._alarms = silence.alarm_packages(self.serial)
        return self._alarms

    def undo(self, item: Dict[str, str]) -> None:
        """Turn a suspect back on for a test; its journal entry stays."""
        package = item["package"]
        if item["kind"] == "disabled":
            if package in adb.package_set(self.serial, "-d"):
                phone.enable_one(self.serial, package, self.applied, record=False)
            return
        if adb.notification_grant(self.serial, package) is False:
            silence.unsilence_one(self.serial, package, self.applied, record=False)

    def reapply(self, item: Dict[str, str], holders, ime) -> None:
        """Make the change again, with its journal entry as the baseline."""
        package = item["package"]
        record = self.applied.get(JOURNAL_SECTION[item["kind"]], {}).get(package) or {}
        if item["kind"] == "disabled":
            phone.disable_one(
                self.serial, package, self.meta, self.applied,
                why=str(record.get("why", "bisect")), profile=str(record.get("profile", "")) or None,
                holders=holders, ime=ime, never=self.never, journal_baseline=True,
            )
            return
        silence.silence_one(
            self.serial, package, self.meta, self.applied, why=str(record.get("why", "bisect")),
            holders=holders, ime=ime, never=self.never, alarms=self.alarms(),
        )


def prune(ph: Phone, entry: Dict[str, Any]) -> None:
    """Drop suspects that are gone (uninstalled after an OTA) or no longer in the journal."""
    installed = ph.installed()
    drop = []
    for item in entry["suspects"]:
        package = item["package"]
        if package not in installed:
            print(f"SKIP {package}: not installed on this phone any more (an update may have removed it)")
            drop.append(item)
        elif package not in ph.applied.get(JOURNAL_SECTION[item["kind"]], {}):
            print(f"SKIP {package}: no longer in the undo record (changed by hand?); leaving it as it is")
            drop.append(item)
    if drop:
        for field in ("suspects", "remaining", "testing", "undone"):
            entry[field] = _without(entry.get(field, []), drop)
        entry.setdefault("skipped", []).extend(drop)


def reconcile(ph: Phone, entry: Dict[str, Any], target: List[Dict[str, str]]) -> None:
    """Make exactly `target` undone, in batches of five, verifying after each batch.

    `entry["undone"]` is saved after every change, so an interrupted step leaves an exact record.
    A failed batch puts back what it re-applied (undone again), saves, and stops with exit 2.
    """
    actions = [("undo", item) for item in _without(target, entry["undone"])]
    actions += [("reapply", item) for item in _without(entry["undone"], target)]
    batches = [actions[i : i + BATCH] for i in range(0, len(actions), BATCH)] or [[]]
    for batch in batches:
        holders, ime = phone.guard_roles(ph.serial, ph.probe)
        reapplied: List[Dict[str, str]] = []
        try:
            for action, item in batch:
                if action == "undo":
                    ph.undo(item)
                    entry["undone"].append(item)
                else:
                    ph.reapply(item, holders, ime)
                    entry["undone"] = _without(entry["undone"], [item])
                    reapplied.append(item)
                save_search(ph.serial, entry)
            result = checks.verify_checks(ph.serial)
        except BaseException:
            _put_back(ph, entry, reapplied)
            raise
        if checks.has_failures(result):
            checks.print_checks(result)
            _put_back(ph, entry, reapplied)
            ui.die(
                "the phone check failed after this step; the search is saved. Run `cleanyourphone verify`, "
                "then `cleanyourphone bisect abort` or `cleanyourphone restore`."
            )


def _put_back(ph: Phone, entry: Dict[str, Any], reapplied: List[Dict[str, str]]) -> None:
    for item in reapplied:
        try:
            ph.undo(item)
            entry["undone"].append(item)
        except BaseException as exc:  # keep trying the rest, then report
            print(f"ROLLBACK FAILED {item['package']}: {exc}", file=sys.stderr)
    save_search(ph.serial, entry)


def keep_culprit(ph: Phone, culprit: Dict[str, str]) -> None:
    section = ph.applied.setdefault(JOURNAL_SECTION[culprit["kind"]], {})
    section.pop(culprit["package"], None)
    ph.applied.setdefault("kept", {})[culprit["package"]] = {
        "at": adb.now(),
        "reason": "found by bisect",
        "kind": culprit["kind"],
    }
    phone.save_applied(ph.serial, ph.applied)


# --- commands --------------------------------------------------------------------------------


def _quiet(args: argparse.Namespace):
    """In JSON mode, progress lines go to stderr so stdout is one JSON document."""
    return contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext()


def _finish(args: argparse.Namespace, entry: Optional[Dict[str, Any]], names: Names, before: str = "") -> int:
    if args.json:
        ui.print_json(view(entry, names))
    else:
        if before:
            print(before)
        print(describe(entry, names))
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    if in_progress(serial):
        ui.die(
            "a search is already in progress on this phone. See it with `cleanyourphone bisect status`, "
            "answer it with `bisect fixed` or `bisect still-broken`, or stop it with `bisect abort`."
        )
    with _quiet(args):
        ph = Phone(serial)
        suspects = suspects_from(ph.applied, args.last_session)
        entry: Dict[str, Any] = {
            "state": "testing", "started_at": adb.now(), "last_session": bool(args.last_session),
            "suspects": suspects, "remaining": list(suspects), "testing": [], "undone": [], "step": 1,
        }
        prune(ph, entry)
        if not entry["suspects"]:
            ui.die(
                "there is nothing to check: CleanYourPhone has no recorded change on this phone"
                + (" from the last session" if args.last_session else "") + "."
            )
        entry["remaining"] = list(entry["suspects"])
        entry["testing"] = half(entry["remaining"])
        save_search(serial, entry)
        reconcile(ph, entry, entry["testing"])
        save_search(serial, entry)
    count = len(entry["suspects"])
    return _finish(
        args, entry, ph.names,
        f"Checking {count} change(s) CleanYourPhone made. This takes about {tests_for(count)} test(s).\n",
    )


def _answer(args: argparse.Namespace, fixed: bool) -> int:
    serial = adb.pick_serial(args.serial)
    entry = in_progress(serial)
    if not entry:
        ui.die("no search in progress on this phone. Start one with `cleanyourphone bisect start`.")
    with _quiet(args):
        ph = Phone(serial)
        before = list(entry["testing"])
        prune(ph, entry)
        if entry["remaining"] and not entry["testing"]:
            # Every app under test is gone: this answer says nothing; test the next half instead.
            print("NOTE: the apps in this test are no longer there; starting the next test instead.")
            state, remaining, testing, culprit = "testing", entry["remaining"], half(entry["remaining"]), None
        elif not entry["remaining"]:
            state, remaining, testing, culprit = "not_caused", [], [], None
        else:
            if not _same(before, entry["testing"]):
                print("NOTE: some apps in this test are no longer there; the answer applies to the rest.")
            state, remaining, testing, culprit = advance(entry["remaining"], entry["testing"], fixed)
        target = [culprit] if culprit else testing
        reconcile(ph, entry, target)
        if culprit:
            keep_culprit(ph, culprit)
        entry.update(state=state, remaining=remaining, testing=testing, culprit=culprit,
                     last_answer="fixed" if fixed else "still-broken")
        if state == "testing":
            entry["step"] = int(entry.get("step", 1)) + 1
        save_search(serial, entry)
    return _finish(args, entry, ph.names)


def cmd_fixed(args: argparse.Namespace) -> int:
    return _answer(args, True)


def cmd_still_broken(args: argparse.Namespace) -> int:
    return _answer(args, False)


def cmd_status(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    entry = load_search(serial)
    probe = None
    try:
        probe = adb.probe_device(serial)
    except adb.AdbError:
        pass
    return _finish(args, entry, Names(probe))


def cmd_abort(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    entry = in_progress(serial)
    if not entry:
        if args.json:
            ui.print_json(view(load_search(serial), Names()))
        else:
            print("No search in progress on this phone; nothing to stop.")
        return 0
    with _quiet(args):
        ph = Phone(serial)
        prune(ph, entry)
        reconcile(ph, entry, [])
        entry.update(state="aborted", ended_by="abort", testing=[], culprit=None)
        save_search(serial, entry)
    return _finish(args, entry, ph.names)


def add_subparsers(sub: argparse._SubParsersAction) -> None:
    bisect = sub.add_parser(
        "bisect", help="something stopped working: find which change caused it, one test at a time"
    )
    bisect.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    steps = bisect.add_subparsers(dest="bisect_command", required=True)
    start = steps.add_parser("start", help="start a search over the changes this tool made")
    start.add_argument("--last-session", action="store_true", help="only the changes of the newest session")
    start.set_defaults(func=cmd_start)
    fixed = steps.add_parser("fixed", help="the person says the problem is gone")
    fixed.set_defaults(func=cmd_fixed)
    broken = steps.add_parser("still-broken", help="the person says the problem still happens")
    broken.set_defaults(func=cmd_still_broken)
    status = steps.add_parser("status", help="show the search in progress and what to ask")
    status.set_defaults(func=cmd_status)
    abort = steps.add_parser("abort", help="stop and put every change back as before the search")
    abort.set_defaults(func=cmd_abort)
    for parser in (start, fixed, broken, status, abort):
        parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
