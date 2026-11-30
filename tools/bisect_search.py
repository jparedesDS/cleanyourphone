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
- A step is saved as `pending` (answer, target, next state) before the phone is touched and cleared
  only when it finishes, so a killed step is resumed by running the same answer again. What is
  undone is always re-read from the phone, never trusted from the file.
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
    from . import adb, catalog, checks, phone, profiles, protected, silence, ui, upkeep
except ImportError:  # run from tools/
    import adb  # type: ignore
    import catalog  # type: ignore
    import checks  # type: ignore
    import phone  # type: ignore
    import profiles  # type: ignore
    import protected  # type: ignore
    import silence  # type: ignore
    import ui  # type: ignore
    import upkeep  # type: ignore

KINDS = ("disabled", "silenced")
JOURNAL_SECTION = {"disabled": "packages", "silenced": "silenced"}
BATCH = 5
TERMINAL = ("found", "not_caused", "aborted")
FOUND_REASON = "found by bisect"
# A profile `why` that only says the app is protected is not a name.
NOT_A_NAME = "Protected by CleanYourPhone"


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


def end_by_restore(serial: str, applied: Optional[Dict[str, Any]] = None) -> None:
    """`restore` put everything back: a search in progress is over (state `aborted`).

    A `found` step that did not finish never concluded, so its `kept` entry is dropped. With
    `applied` (the journal `restore` is about to save), the entry is dropped from it in place.
    """
    try:
        entry = in_progress(serial)
    except (adb.AdbError, adb.StateError):
        return
    if entry:
        pending = entry.get("pending")
        culprit = ((pending or {}).get("next") or {}).get("culprit") if isinstance(pending, dict) else None
        if culprit:
            journal = applied
            try:
                if journal is None:
                    journal = phone.load_applied(serial)
                if _found_kept(journal, culprit):
                    journal["kept"].pop(culprit["package"], None)
                    if applied is None:
                        phone.save_applied(serial, journal)
            except adb.AdbError:
                pass
        entry.update(state="aborted", ended_by="restore", testing=[], undone=[], pending=None)
        save_search(serial, entry)
        print("NOTE: the search for what broke was stopped; restore put everything back.")


def _pending_answer(entry: Optional[Dict[str, Any]]) -> Optional[str]:
    pending = (entry or {}).get("pending")
    return str(pending["answer"]) if isinstance(pending, dict) and pending.get("answer") else None


def unfinished_message(answer: str) -> str:
    return f"the last step did not finish; run `cleanyourphone bisect {answer}` again"


def doctor_line(serial: str) -> Optional[str]:
    entry = in_progress(serial)
    if not entry:
        return None
    pending = _pending_answer(entry)
    if pending:
        return f"in progress, but {unfinished_message(pending)} (or `cleanyourphone bisect abort`)"
    return (
        f"in progress ({len(entry['remaining'])} change(s) still suspect, up to "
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
    """Worst case number of answers for `count` suspects: ceil(log2(n)) + 1, and 1 for one suspect.

    The extra test is the last suspect tested alone (it may be the culprit, or nothing may be).
    """
    if count <= 0:
        return 0
    if count == 1:
        return 1
    return math.ceil(math.log2(count)) + 1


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
    """Plain names: the ads catalog first, then a profile's `name` (or the start of its `why`), else
    the package. Never a label that only says the app is protected."""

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
                    if text and not text.startswith(NOT_A_NAME):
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


def _together(entry: Dict[str, Any]) -> List[Dict[str, str]]:
    return list(entry.get("together") or []) if entry.get("state") == "not_caused" else []


def view(entry: Optional[Dict[str, Any]], names: Names) -> Dict[str, Any]:
    """The shared JSON shape for `bisect <sub> --json` (plus `pending` and `together`)."""
    if not entry:
        return {"state": "idle", "testing": [], "remaining": 0, "steps_left": 0, "culprit": None,
                "pending": None, "together": []}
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
        "pending": _pending_answer(entry) if state == "testing" else None,
        "together": [{"kind": i["kind"], "package": i["package"]} for i in _together(entry)],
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
            "Every other change is back in place.\n"
            "It stays on. CleanYourPhone will not offer it again in `ads`; if you disable it by hand later, "
            "the problem may come back."
        )
    if state == "not_caused":
        together = _together(entry)
        if together:
            lines = [
                "Undoing these apps together made it work, but no single one did; they may work together:",
            ]
            lines += [f"  - {_label(item, names)}" for item in together]
            lines += [
                "Every change is back in place. To keep them all on, run:",
                "  cleanyourphone enable <package>   (for a turned-off app)",
                "  cleanyourphone unsilence <package>   (for silenced notifications)",
            ]
            return "\n".join(lines)
        return (
            "The problem is not caused by the changes CleanYourPhone made: it still happened with all\n"
            "of them undone. Every change is back in place. Look for another cause (an update, a\n"
            "setting, the app itself)."
        )
    if state == "aborted":
        if entry.get("ended_by") == "restore":
            return "The search was stopped: `restore` put everything back as before the cleanup."
        left_on = [item["package"] for item in entry.get("left_on") or [] if item.get("on")]
        text = "The search was stopped. Every change is back in place, as before the search."
        if left_on:
            text = (
                "The search was stopped. Every other change is back in place, as before the search.\n"
                "Left on because it is now protected: " + ", ".join(left_on) + " (see the SKIP lines above)."
            )
        return text
    lines = []
    pending = _pending_answer(entry)
    if pending:
        lines += [
            f"Warning: {unfinished_message(pending)}.",
            "To stop instead and put everything back: cleanyourphone bisect abort",
            "",
        ]
    lines += [
        f"Test {entry.get('step', 1)}. {len(entry['remaining'])} change(s) are still suspect; "
        f"up to {steps_left(entry)} test(s) left, counting this one.",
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


def _found_kept(applied: Dict[str, Any], item: Dict[str, str]) -> Optional[Dict[str, Any]]:
    record = (applied.get("kept") or {}).get(item["package"])
    if isinstance(record, dict) and record.get("reason") == FOUND_REASON and record.get("kind") == item["kind"]:
        return record
    return None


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

    def undone_now(self, items: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """Which suspects are undone on the phone right now (enabled, or notifications granted)."""
        disabled = adb.package_set(self.serial, "-d")
        found = []
        for item in items:
            if item["kind"] == "disabled":
                if item["package"] not in disabled:
                    found.append(item)
            elif adb.notification_grant(self.serial, item["package"]) is True:
                found.append(item)
        return found

    def undo(self, item: Dict[str, str]) -> None:
        """Turn a suspect back on for a test; its journal entry stays."""
        package = item["package"]
        if item["kind"] == "disabled":
            if package in adb.package_set(self.serial, "-d"):
                phone.enable_one(self.serial, package, self.applied, record=False)
            return
        if adb.notification_grant(self.serial, package) is False:
            silence.unsilence_one(self.serial, package, self.applied, record=False)

    def reapply(self, item: Dict[str, str], holders, ime) -> bool:
        """Make the change again, with its journal entry as the baseline. True when it is changed."""
        package = item["package"]
        section = self.applied.setdefault(JOURNAL_SECTION[item["kind"]], {})
        kept = _found_kept(self.applied, item)
        if kept:
            # A found culprit going back (abort after an unfinished `found` step): it is no longer
            # kept, and its journal entry comes back when the `kept` record has it.
            if package not in section and isinstance(kept.get("record"), dict):
                section[package] = kept["record"]
            self.applied["kept"].pop(package, None)
            phone.save_applied(self.serial, self.applied)
        record = section.get(package) or {}
        if item["kind"] == "disabled":
            phone.disable_one(
                self.serial, package, self.meta, self.applied,
                why=str(record.get("why", "bisect")), profile=str(record.get("profile", "")) or None,
                holders=holders, ime=ime, never=self.never, journal_baseline=True,
            )
            return package in adb.package_set(self.serial, "-d")
        changed = silence.silence_one(
            self.serial, package, self.meta, self.applied, why=str(record.get("why", "bisect")),
            holders=holders, ime=ime, never=self.never, alarms=self.alarms(),
        )
        if changed:
            return True
        if adb.notification_grant(self.serial, package) is False:
            return True  # already silenced
        # Still on, or unreadable: unknown, so it does not count as re-applied.
        print(f"SKIP {package}: its notifications could not be turned off again; they stay on")
        return False


def _now_blocked(ph: Phone, item: Dict[str, str], holders, ime) -> Optional[str]:
    """Why a suspect must not be changed again now: protected, never-touch, a role holder, or (to
    silence) an alarm app."""
    package = item["package"]
    return (
        protected.reason(package)
        or ("the matching profile marks it as never-touch" if package in ph.never else None)
        or profiles.role_conflict(package, holders, ime)
        or (silence.ALARM_REASON if item["kind"] == "silenced" and package in ph.alarms() else None)
    )


def prune(ph: Phone, entry: Dict[str, Any]) -> List[Dict[str, str]]:
    """Drop suspects that are gone (uninstalled after an OTA), no longer in the journal, or now
    protected / never-touch / a role holder. A dropped suspect is never changed again: one that is
    on stays on, and the SKIP line says how to clear its record."""
    installed = ph.installed()
    holders, ime = phone.guard_roles(ph.serial, ph.probe)
    drop = []
    for item in entry["suspects"]:
        package = item["package"]
        if package not in installed:
            print(f"SKIP {package}: not installed on this phone any more (an update may have removed it)")
            drop.append(item)
        elif package not in ph.applied.get(JOURNAL_SECTION[item["kind"]], {}) and not _found_kept(ph.applied, item):
            print(f"SKIP {package}: no longer in the undo record (changed by hand?); leaving it as it is")
            drop.append(item)
        else:
            reason = _now_blocked(ph, item, holders, ime)
            if reason:
                on = bool(ph.undone_now([item]))
                if not on:
                    undo = "unsilence" if item["kind"] == "silenced" else "enable"
                    ui.die(
                        f"{ph.names(package)} is now protected and still off. Turn it back on first: "
                        f"`cleanyourphone {undo} {package}` (or `unsilence {package}`), then run the same "
                        "command again."
                    )
                print(f"SKIP {package}: {upkeep.protected_line(package, reason, on, item['kind'])}")
                drop.append(item)
                entry.setdefault("left_on", []).append({**item, "on": on})
    if drop:
        for field in ("suspects", "remaining", "testing", "undone", "together"):
            entry[field] = _without(entry.get(field) or [], drop)
        pending = entry.get("pending")
        if isinstance(pending, dict):
            pending["target"] = _without(pending.get("target") or [], drop)
            following = pending.get("next") or {}
            for field in ("remaining", "testing", "together"):
                following[field] = _without(following.get(field) or [], drop)
            culprit = following.get("culprit")
            if culprit and not _without([culprit], drop):
                following.update(state="not_caused", culprit=None)
                pending["target"] = []
        entry.setdefault("skipped", []).extend(drop)
    return drop


def reconcile(ph: Phone, entry: Dict[str, Any], target: List[Dict[str, str]], keep_going: bool = False) -> None:
    """Make exactly `target` undone, in batches of five, verifying after each batch.

    What is undone is first re-read from the phone (the file may be stale after a kill), and
    `entry["undone"]` is saved after every change. A failed batch puts back what it re-applied
    (undone again), saves, and stops with exit 2. With `keep_going` (abort), a re-apply that a guard
    refuses is skipped with a message and the others go on.
    """
    entry["undone"] = ph.undone_now(entry["suspects"])
    save_search(ph.serial, entry)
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
                    try:
                        changed = ph.reapply(item, holders, ime)
                    except SystemExit:
                        if not keep_going:
                            raise
                        print(
                            f"SKIP {item['package']}: it could not be changed again (see the reason above) "
                            "and stays on. To undo every change instead: cleanyourphone restore"
                        )
                        continue
                    if changed:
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
    """Move the culprit from the journal to `kept`; repeating it is harmless."""
    section = ph.applied.setdefault(JOURNAL_SECTION[culprit["kind"]], {})
    if culprit["package"] not in section and _found_kept(ph.applied, culprit):
        return
    record = section.pop(culprit["package"], None)
    kept = {"at": adb.now(), "reason": FOUND_REASON, "kind": culprit["kind"]}
    if isinstance(record, dict):
        kept["record"] = record
    ph.applied.setdefault("kept", {})[culprit["package"]] = kept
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


def _run_step(ph: Phone, entry: Dict[str, Any], keep_going: bool = False) -> None:
    """Apply the saved pending step: phone first, then the journal move, then the new state."""
    pending = entry["pending"]
    following = pending["next"]
    reconcile(ph, entry, pending["target"], keep_going=keep_going)
    # Never report a clean result while something beyond this step's target is still undone.
    undone = ph.undone_now(entry["suspects"])
    still = _without(undone, pending["target"])
    if still:
        entry["undone"] = undone
        save_search(ph.serial, entry)
        ui.die(
            "not everything is back in place; still on: " + ", ".join(_label(i, ph.names) for i in still)
            + ". Run `cleanyourphone restore` to undo every change, or try the same answer again: "
            f"`cleanyourphone bisect {pending['answer']}`."
        )
    if following.get("culprit"):
        keep_culprit(ph, following["culprit"])
    entry.update(following)
    entry["pending"] = None
    save_search(ph.serial, entry)


def cmd_start(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    current = in_progress(serial)
    resume = current is not None and _pending_answer(current) == "start"
    if current and not resume:
        pending = _pending_answer(current)
        ui.die(
            (unfinished_message(pending) + "." if pending else "a search is already in progress on this phone.")
            + " See it with `cleanyourphone bisect status`, answer it with `bisect fixed` or "
            "`bisect still-broken`, or stop it with `bisect abort`."
        )
    with _quiet(args):
        ph = Phone(serial)
        if resume:
            entry = current
            prune(ph, entry)
        else:
            suspects = suspects_from(ph.applied, args.last_session)
            entry = {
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
            entry["pending"] = {"answer": "start", "target": entry["testing"], "next": {}}
            save_search(serial, entry)
        _run_step(ph, entry)
    count = len(entry["suspects"])
    return _finish(
        args, entry, ph.names,
        f"Checking {count} change(s) CleanYourPhone made. This takes up to {tests_for(count)} test(s).\n",
    )


def _answer(args: argparse.Namespace, fixed: bool) -> int:
    answer = "fixed" if fixed else "still-broken"
    serial = adb.pick_serial(args.serial)
    entry = in_progress(serial)
    if not entry:
        ui.die("no search in progress on this phone. Start one with `cleanyourphone bisect start`.")
    pending = _pending_answer(entry)
    if pending and pending != answer:
        ui.die(unfinished_message(pending) + " (or `cleanyourphone bisect abort` to stop).")
    with _quiet(args):
        ph = Phone(serial)
        before = list(entry["testing"])
        prune(ph, entry)
        if not pending:
            together = list(entry.get("together") or [])
            if entry["remaining"] and not entry["testing"]:
                # Every app under test is gone: this answer says nothing; test the next half instead.
                print("NOTE: the apps in this test are no longer there; starting the next test instead.")
                state, remaining, testing, culprit = "testing", entry["remaining"], half(entry["remaining"]), None
            elif not entry["remaining"]:
                state, remaining, testing, culprit = "not_caused", [], [], None
            else:
                if not _same(before, entry["testing"]):
                    print("NOTE: some apps in this test are no longer there; the answer applies to the rest.")
                if fixed:
                    together = list(entry["testing"])
                state, remaining, testing, culprit = advance(entry["remaining"], entry["testing"], fixed)
            following = {
                "state": state, "remaining": remaining, "testing": testing, "culprit": culprit,
                "together": together, "last_answer": answer,
                "step": int(entry.get("step", 1)) + (1 if state == "testing" else 0),
            }
            entry["pending"] = {"answer": answer, "target": [culprit] if culprit else testing, "next": following}
            save_search(serial, entry)
        _run_step(ph, entry)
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
        # Abort always wins over an unfinished step: it is the way back.
        entry["pending"] = {
            "answer": "abort", "target": [],
            "next": {"state": "aborted", "ended_by": "abort", "testing": [], "culprit": None},
        }
        save_search(serial, entry)
        prune(ph, entry)
        _run_step(ph, entry, keep_going=True)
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
