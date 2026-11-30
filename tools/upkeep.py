"""After a system update, a reset or a second phone: `recheck`, `reapply`, `export`, `import`.

- `recheck` compares the undo journal (`packages` and `silenced`) with the phone: apps the system
  turned back on, apps whose notifications came back, journal apps that are now protected (for
  example an updater an older version disabled) and whether the build changed since the newest
  backup. Apps the person kept on after `bisect` (`applied["kept"]`) are never listed, nor are apps
  a search in progress undid for a test (`"bisect_in_progress": true`); `reapply` refuses during one.
- `reapply` turns them off again through every guard: a backup for the current build, the
  protected list, the never list, the role holders, at most five apps per batch and a verify after
  each batch (`phone.apply_rows` with the journal entry as the baseline; `silence.silence_one`).
  A newly protected app is reported, never changed. Without `--yes` it only says what it would do.
- `export` saves the selection (`cleanyourphone-selection/1`) with brand, model and Android version
  only: no serial, fingerprint, device key or IP. It refuses to write a file that would hold one.
- `import` reads a selection and prints the plan for this phone. It never changes the phone.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:  # imported as tools.upkeep
    from . import adb, checks, phone, profiles, protected, silence, ui
except ImportError:  # run from tools/
    import adb  # type: ignore
    import checks  # type: ignore
    import phone  # type: ignore
    import profiles  # type: ignore
    import protected  # type: ignore
    import silence  # type: ignore
    import ui  # type: ignore

FORMAT = "cleanyourphone-selection/1"
MAX_IMPORT_BYTES = 1024 * 1024
BATCH = 5
RECHECK_KEYS = ("reenabled", "unsilenced", "protected_now", "fingerprint_changed", "bisect_in_progress")
SEARCH_REFUSAL = (
    "a search for what broke is in progress on this phone (some apps are on only for a test); "
    "finish or abort the search first: `cleanyourphone bisect status`"
)
MAX_WHY = 200


def _bisect():
    """`bisect_search` imports this module; imported on first use, like `phone._bisect`."""
    try:
        from . import bisect_search
    except ImportError:
        import bisect_search  # type: ignore
    return bisect_search


def protected_line(package: str, reason: str, on: bool, kind: str = "disabled") -> str:
    """One wording for a recorded change whose app is now protected (or never-touch, or a role
    holder), shared by `recheck`, `reapply` and `bisect`."""
    undo = "unsilence" if kind == "silenced" else "enable"
    if on:
        return f"now protected ({reason}); leave it on; `cleanyourphone {undo} {package}` clears the record"
    return (f"now protected ({reason}); an older version turned it off and it should be on. "
            f"Turn it back on: cleanyourphone {undo} {package}")


def under_test(serial: str) -> Optional[set]:
    """(kind, package) pairs a search in progress has undone for a test, or None without a search."""
    search = _bisect().in_progress(serial)
    if not search:
        return None
    found = set()
    pending = search.get("pending") if isinstance(search.get("pending"), dict) else {}
    for item in list(search.get("undone") or []) + list(search.get("testing") or []) + list(pending.get("target") or []):
        if isinstance(item, dict) and item.get("kind") and item.get("package"):
            found.add((item["kind"], item["package"]))
    return found


def clean_text(value: str) -> str:
    """One line of plain text: control and format characters (newlines, tabs, ESC) become spaces,
    runs of whitespace collapse to one, at most `MAX_WHY` characters. A selection file's reason is
    printed to the person and relayed by an agent, so it must not be able to fake an output line."""
    text = "".join(" " if unicodedata.category(char).startswith("C") else char for char in str(value))
    return " ".join(text.split())[:MAX_WHY].rstrip()


def _kept(applied: Dict[str, Any], kind: str) -> set:
    """Apps the person chose to keep on (after `bisect`) for one kind of change."""
    kept = applied.get("kept") or {}
    if not isinstance(kept, dict):
        return set()
    return {
        package for package, record in kept.items()
        if not isinstance(record, dict) or record.get("kind") in (None, "", kind)
    }


def _section(applied: Dict[str, Any], name: str) -> Dict[str, Any]:
    value = applied.get(name) or {}
    return value if isinstance(value, dict) else {}


def _fingerprint_changed(serial: str, probe: Optional[Dict[str, Any]]) -> bool:
    _, meta = adb.latest_backup(serial)
    if not meta:
        return False
    recorded = str((meta.get("probe") or {}).get("fingerprint", "")).strip()
    current = str((probe or {}).get("fingerprint") or adb.getprop(serial, "ro.build.fingerprint")).strip()
    return recorded != current


def scan(serial: str, probe: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`recheck` plus `notes` (SKIP lines for missing or invalid journal entries)."""
    applied = phone.load_applied(serial)
    packages = _section(applied, "packages")
    silenced = _section(applied, "silenced")
    testing = under_test(serial)
    result: Dict[str, Any] = {"reenabled": [], "unsilenced": [], "protected_now": [], "notes": [],
                              "protected_on": set(), "bisect_in_progress": testing is not None}
    testing = testing or set()
    notes = result["notes"]
    if packages or silenced:
        enabled = adb.package_set(serial, "-e")
        installed = enabled | adb.package_set(serial, "-d")
        kept = _kept(applied, "disabled")
        for package in packages:
            if package in kept:
                continue
            if not adb.valid_package(package):
                notes.append(f"SKIP {package!r}: not a valid package name in the undo record")
                continue
            if package not in installed:
                notes.append(f"SKIP {package}: not installed on this phone any more (an update may have removed it)")
                continue
            reason = protected.reason(package)
            if reason:
                result["protected_now"].append({"package": package, "reason": reason})
                if package in enabled:
                    result["protected_on"].add(package)
            elif package in enabled and ("disabled", package) not in testing:
                result["reenabled"].append(package)
        sdk = int((probe or {}).get("sdk") or silence.phone_sdk(serial)) if silenced else 0
        if silenced and sdk < silence.MIN_SDK:
            unchecked = [package for package in silenced if package not in _kept(applied, "silenced")]
            if unchecked:
                notes.append(
                    f"NOTE: {len(unchecked)} silenced app(s) cannot be checked on Android "
                    f"{(probe or {}).get('android') or 'below 13'}: it has no notification permission."
                )
        if sdk >= silence.MIN_SDK:
            kept = _kept(applied, "silenced")
            for package in silenced:
                if package in kept:
                    continue
                if not adb.valid_package(package):
                    notes.append(f"SKIP {package!r}: not a valid package name in the undo record")
                    continue
                if package not in installed:
                    notes.append(
                        f"SKIP {package}: not installed on this phone any more (an update may have removed it)"
                    )
                    continue
                reason = protected.reason(package)
                if reason:
                    on = adb.notification_grant(serial, package) is True
                    notes.append(f"SKIP {package}: {protected_line(package, reason, on, 'silenced')}")
                elif ("silenced", package) not in testing and adb.notification_grant(serial, package) is True:
                    result["unsilenced"].append(package)
    result["fingerprint_changed"] = _fingerprint_changed(serial, probe)
    return result


def recheck(serial: str) -> Dict[str, Any]:
    """`{"reenabled": [pkg], "unsilenced": [pkg], "protected_now": [{"package", "reason"}],
    "fingerprint_changed": bool, "bisect_in_progress": bool}` for the phone behind `serial`. Reads only."""
    data = scan(serial)
    return {key: data[key] for key in RECHECK_KEYS}


def _enable_hint(rows: List[Dict[str, str]]) -> str:
    return "cleanyourphone enable " + " ".join(row["package"] for row in rows)


def doctor_lines(serial: str, probe: Optional[Dict[str, Any]] = None) -> List[str]:
    """The `doctor` lines for apps turned back on and apps now protected; [] when none."""
    try:
        data = scan(serial, probe)
    except adb.UnknownDeviceError:
        return []  # doctor already says the phone cannot be identified
    lines = []
    back = len(data["reenabled"]) + len(data["unsilenced"])
    if back:
        lines.append(
            f"Turned on .. {back} app(s) turned back on (by an update or by hand) ({len(data['reenabled'])} disabled, "
            f"{len(data['unsilenced'])} silenced). See: cleanyourphone recheck; "
            "turn off again: cleanyourphone reapply"
        )
    if data["protected_now"]:
        lines.append(
            f"Protected .. {len(data['protected_now'])} app(s) this tool turned off are now protected; "
            f"turn back on: {_enable_hint(data['protected_now'])}"
        )
    return lines


def _protected_line(row: Dict[str, str], on: set) -> str:
    return f"PROTECTED {row['package']}: " + protected_line(row["package"], row["reason"], row["package"] in on)


def _quiet(args: argparse.Namespace):
    """In JSON mode, progress lines go to stderr so stdout is one JSON document."""
    return contextlib.redirect_stdout(sys.stderr) if getattr(args, "json", False) else contextlib.nullcontext()


# --- recheck ---------------------------------------------------------------------------------


def cmd_recheck(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    with _quiet(args):
        data = scan(serial)
        for note in data["notes"]:
            print(note)
    if getattr(args, "json", False):
        ui.print_json({key: data[key] for key in RECHECK_KEYS})
        return 0
    if data["fingerprint_changed"]:
        print("The phone's build changed since the newest backup (a system update?). "
              "Run `cleanyourphone backup` before `cleanyourphone reapply`.")
    if data["reenabled"]:
        print(f"Turned back on (by an update or by hand): {len(data['reenabled'])}")
        for package in data["reenabled"]:
            print(f"  {package}")
    if data["unsilenced"]:
        print(f"Notifications back on ({len(data['unsilenced'])}):")
        for package in data["unsilenced"]:
            print(f"  {package}")
    for row in data["protected_now"]:
        print(_protected_line(row, data["protected_on"]))
    if data["reenabled"] or data["unsilenced"]:
        print("Turn them off again: cleanyourphone reapply (shows what it would do), then cleanyourphone reapply --yes")
    elif not data["protected_now"]:
        print("Nothing came back on.")
    return 0


# --- reapply ---------------------------------------------------------------------------------


def _silence_batches(serial: str, probe: Dict[str, Any], meta: Dict[str, Any], rows: List[Dict[str, str]],
                     never: set, alarms: set) -> None:
    """`cmd_silence` per batch of five: roles re-read, read-back, verify, grant back on failure."""
    for start in range(0, len(rows), BATCH):
        batch = rows[start:start + BATCH]
        holders, ime = phone.guard_roles(serial, probe)
        applied = phone.load_applied(serial)
        done: List[str] = []
        failed = ""
        try:
            for row in batch:
                silence.silence_one(serial, row["package"], meta, applied, why=row["why"], holders=holders,
                                    ime=ime, done=done, never=never, alarms=alarms)
            if done:
                granted = silence.still_granted(serial, done)
                if granted:
                    failed = "notifications are still on for " + ", ".join(granted)
                else:
                    result = checks.verify_checks(serial)
                    checks.print_checks(result)
                    if checks.has_failures(result):
                        failed = "verification failed after the batch"
        except BaseException:
            silence.rollback_silence(serial, done, applied)
            raise
        if failed:
            silence.rollback_silence(serial, done, applied)
            ui.die(f"{failed}; the batch was granted back. Stop and investigate.")


def cmd_reapply(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    if _bisect().in_progress(serial):
        ui.die(SEARCH_REFUSAL)
    probe = phone.guard_writable(serial)
    folder, meta = phone.require_backup(serial, probe)
    data = scan(serial, probe)
    for note in data["notes"]:
        print(note)
    for row in data["protected_now"]:
        print(_protected_line(row, data["protected_on"]))

    never = profiles.never_for_phone(probe)
    holders, ime = phone.guard_roles(serial, probe)
    applied = phone.load_applied(serial)
    packages = _section(applied, "packages")
    silenced = _section(applied, "silenced")
    alarms = silence.alarm_packages(serial) if data["unsilenced"] else set()

    def blocked(package: str, kind: str) -> Optional[str]:
        if package in never:
            return "the matching profile marks it as never-touch"
        conflict = profiles.role_conflict(package, holders, ime)
        if conflict:
            return conflict
        if kind == "silenced" and package in alarms:
            return silence.ALARM_REASON
        return None

    disable_rows: List[Dict[str, str]] = []
    for package in data["reenabled"]:
        reason = blocked(package, "disabled")
        if reason:
            print(f"SKIP {package}: {reason}; it stays on")
            continue
        record = packages.get(package) or {}
        disable_rows.append({"package": package, "why": str(record.get("why", "") or "reapply"),
                             "profile": str(record.get("profile", ""))})
    silence_rows: List[Dict[str, str]] = []
    for package in data["unsilenced"]:
        reason = blocked(package, "silenced")
        if reason:
            print(f"SKIP {package}: {reason}; its notifications stay on")
            continue
        record = silenced.get(package) or {}
        silence_rows.append({"package": package, "why": str(record.get("why", "") or "reapply")})

    if not disable_rows and not silence_rows:
        print("Nothing to turn off again.")
        return 0
    verb = "" if args.yes else "WOULD "
    for row in disable_rows:
        print(f"  {verb}DISABLE {row['package']}")
    for row in silence_rows:
        print(f"  {verb}SILENCE {row['package']}")
    if not args.yes:
        print("")
        print("Dry run: nothing changed. Re-run with --yes to turn these off again "
              f"(in batches of {BATCH}, checking the phone after each).")
        return 0

    print(f"Backup {folder}")
    if disable_rows:
        phone.apply_rows(serial, probe, {}, disable_rows, meta, BATCH, journal_baseline=True, never=never)
    if silence_rows:
        _silence_batches(serial, probe, meta, silence_rows, never, alarms)
    print("")
    print(f"Done. {len(disable_rows)} app(s) turned off and {len(silence_rows)} silenced again. "
          "Undo: cleanyourphone restore")
    return 0


# --- export ----------------------------------------------------------------------------------


def _identifiers(serial: str, probe: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Values that identify this phone and must never be in an exported file."""
    found = [("connection serial", serial), ("build fingerprint", str(probe.get("fingerprint", "")))]
    for prop in ("ro.serialno", "ro.boot.serialno"):
        found.append(("serial number", adb.getprop(serial, prop).strip()))
    key = adb.device_key(serial)
    found += [("device key", key), ("device key", key.split("-", 1)[-1])]
    if ":" in serial:  # Wi-Fi: IP:port or [IPv6]:port
        found.append(("IP address", serial.rsplit(":", 1)[0].strip("[]")))
    # Very short values would match ordinary text; they cannot identify a phone on their own.
    return [(name, value) for name, value in found if len(value) >= 4]


def selection(serial: str, probe: Dict[str, Any]) -> Dict[str, Any]:
    applied = phone.load_applied(serial)
    rows: Dict[str, List[Dict[str, str]]] = {}
    for section, kind in (("packages", "disabled"), ("silenced", "silenced")):
        kept = _kept(applied, kind)
        rows[section] = [
            {"package": package, "why": clean_text(record.get("why", "")) if isinstance(record, dict) else ""}
            for package, record in _section(applied, section).items()
            if package not in kept and adb.valid_package(package)
        ]
    return {
        "format": FORMAT,
        "brand": str(probe.get("brand", "")),
        "model": str(probe.get("model", "")),
        "android": str(probe.get("android", "")),
        "packages": rows["packages"],
        "silenced": rows["silenced"],
    }


def cmd_export(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    probe = adb.probe_device(serial)
    data = selection(serial, probe)
    text = json.dumps(data, indent=2, ensure_ascii=False)
    leaked = sorted({name for name, value in _identifiers(serial, probe) if value in text})
    if leaked:
        ui.die(
            "refusing to export: the file would contain an identifier of this phone ("
            + ", ".join(leaked) + "), probably inside a reason text. Nothing was written."
        )
    if not args.out:
        print(text)
        return 0
    adb.write_json(Path(args.out), data)
    print(f"Saved {len(data['packages'])} disabled and {len(data['silenced'])} silenced app(s) to {args.out}. "
          "It holds no serial, fingerprint or device key.")
    return 0


# --- import ----------------------------------------------------------------------------------


def read_selection(path: str) -> List[Dict[str, str]]:
    """Rows `{"package", "kind", "why"}` from a selection file; dies (exit 2) on anything else."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_IMPORT_BYTES + 1)
    except OSError as exc:
        ui.die(f"cannot read {path}: {exc.strerror or exc}")
    if len(raw) > MAX_IMPORT_BYTES:
        ui.die(f"{path} is larger than 1 MB; it is not a CleanYourPhone selection. Nothing was changed.")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        ui.die(f"{path} is not valid JSON ({exc}). Nothing was changed.")
    except RecursionError:
        ui.die(f"{path} is nested too deeply to be a CleanYourPhone selection. Nothing was changed.")
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        ui.die(f"{path} is not a CleanYourPhone selection (\"format\" must be {FORMAT!r}). Nothing was changed.")
    rows: List[Dict[str, str]] = []
    seen = set()
    for section, kind in (("packages", "disabled"), ("silenced", "silenced")):
        entries = data.get(section, [])
        if not isinstance(entries, list):
            ui.die(f"{path}: {section!r} must be a list. Nothing was changed.")
        for entry in entries:
            package = entry.get("package") if isinstance(entry, dict) else None
            why = entry.get("why", "") if isinstance(entry, dict) else ""
            if not isinstance(package, str) or not adb.valid_package(package) or not isinstance(why, str):
                ui.die(f"{path}: {section!r} has an entry that is not {{\"package\", \"why\"}}: {entry!r:.80}. "
                       "Nothing was changed.")
            if (kind, package) not in seen:
                seen.add((kind, package))
                rows.append({"package": package, "kind": kind, "why": clean_text(why)})
    return rows


def plan_rows(serial: str, rows: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Mark each row `installed` and `blocked` (why it cannot be applied on this phone). Reads only."""
    probe = adb.probe_device(serial)
    installed = adb.package_set(serial, "-e") | adb.package_set(serial, "-d")
    holders, ime = phone.guard_roles(serial, probe)
    never = profiles.never_for_phone(probe)
    sdk = int(probe.get("sdk") or 0)
    wants_silence = any(row["kind"] == "silenced" for row in rows)
    alarms = silence.alarm_packages(serial) if wants_silence and sdk >= silence.MIN_SDK else set()
    applied = phone.load_applied(serial)
    kept = {kind: _kept(applied, kind) for kind in ("disabled", "silenced")}
    planned = []
    for row in rows:
        package = row["package"]
        reason = protected.reason(package)
        if package in kept[row["kind"]]:
            blocked: Optional[str] = "kept on: found by bisect"
        elif reason:
            blocked = f"protected ({reason})"
        elif package in never:
            blocked = "the matching profile marks it as never-touch"
        else:
            blocked = profiles.role_conflict(package, holders, ime)
        if not blocked and row["kind"] == "silenced":
            if sdk < silence.MIN_SDK:
                blocked = ("Android 12 or older has no notification permission; open its notification "
                           f"settings instead: cleanyourphone ads open {package} --notifications")
            elif package in alarms:
                blocked = silence.ALARM_REASON
        planned.append({**row, "installed": package in installed, "blocked": blocked})
    return planned


def cmd_import(args: argparse.Namespace) -> int:
    rows = read_selection(args.file)
    serial = adb.pick_serial(args.serial)
    phone.guard_android_version(serial)  # it prints commands this phone could not run
    with _quiet(args):
        planned = plan_rows(serial, rows)
    if getattr(args, "json", False):
        ui.print_json({"rows": planned})
        return 0
    ready: Dict[str, List[str]] = {"disabled": [], "silenced": []}
    for row in planned:
        label = "DISABLE" if row["kind"] == "disabled" else "SILENCE"
        why = f" ({row['why']})" if row["why"] else ""
        if not row["installed"]:
            print(f"  NOT INSTALLED {row['package']}")
        elif row["blocked"]:
            print(f"  BLOCKED {row['package']}: {row['blocked']}")
        else:
            print(f"  {label} {row['package']}{why}")
            ready[row["kind"]].append(row["package"])
    print("")
    print("Nothing was changed on the phone. Ask the person about each app, then apply in batches of 5:")
    for kind, command in (("disabled", "disable"), ("silenced", "silence")):
        packages = ready[kind]
        for start in range(0, len(packages), BATCH):
            print(f"  cleanyourphone {command} " + " ".join(packages[start:start + BATCH]))
    if not ready["disabled"] and not ready["silenced"]:
        print("  (nothing in this selection can be applied on this phone)")
    return 0


def add_subparsers(sub: argparse._SubParsersAction) -> None:
    recheck_cmd = sub.add_parser("recheck", help="after a system update: which turned-off apps came back on")
    recheck_cmd.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    recheck_cmd.set_defaults(func=cmd_recheck)

    reapply = sub.add_parser("reapply", help="turn off again what was turned back on (by an update or by hand; every guard applies)")
    reapply.add_argument("--yes", action="store_true", help="actually change the phone")
    reapply.set_defaults(func=cmd_reapply)

    export = sub.add_parser("export", help="save this phone's selection to a file (no serial or fingerprint)")
    export.add_argument("--out", metavar="FILE", help="file to write (default: print it)")
    export.set_defaults(func=cmd_export)

    import_cmd = sub.add_parser("import", help="show the plan for this phone from a saved selection; never applies")
    import_cmd.add_argument("file", metavar="FILE")
    import_cmd.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    import_cmd.set_defaults(func=cmd_import)
