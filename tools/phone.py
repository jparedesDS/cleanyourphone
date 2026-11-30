#!/usr/bin/env python3
"""CleanYourPhone guardrail CLI.

A stdlib-only wrapper around adb. It never installs anything on the phone and never uninstalls a
package: the only state changes are `pm disable-user --user 0 <package>` and its undo,
`pm enable <package>`, and on Android 13+ `pm revoke`/`pm grant` of the notification permission
(`silence`/`unsilence`, see silence.py).

Run `python tools/phone.py --help` for the commands.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "0.6.1"

try:  # imported as tools.phone
    from . import adb, brand_text, catalog, checks, connect, connect_text, extra, profiles, protected, reboot, silence, ui
except ImportError:  # run as tools/phone.py
    import adb  # type: ignore
    import brand_text  # type: ignore
    import catalog  # type: ignore
    import checks  # type: ignore
    import connect  # type: ignore
    import connect_text  # type: ignore
    import extra  # type: ignore
    import profiles  # type: ignore
    import protected  # type: ignore
    import reboot  # type: ignore
    import silence  # type: ignore
    import ui  # type: ignore


ANDROID_5_TEXT = ui.ANDROID_5_TEXT  # shared with `common`; defined in ui to avoid an import cycle


def _bisect():
    """`bisect_search` imports this module, so it is imported on first use, not at the top."""
    # Keep phone.py free of module-level mutable state: run as tools/phone.py, bisect_search
    # imports a second copy of this file as `phone`, which would not share such state.
    try:  # imported as tools.phone
        from . import bisect_search
    except ImportError:  # run as tools/phone.py
        import bisect_search  # type: ignore
    return bisect_search


def _common():
    try:  # imported as tools.phone
        from . import common
    except ImportError:  # run as tools/phone.py
        import common  # type: ignore
    return common


def _upkeep():
    """`upkeep` imports this module too; imported on first use for the same reason as `_bisect`."""
    try:  # imported as tools.phone
        from . import upkeep
    except ImportError:  # run as tools/phone.py
        import upkeep  # type: ignore
    return upkeep


def load_applied(serial: str) -> Dict[str, Any]:
    return adb.load_applied(serial)


def save_applied(serial: str, data: Dict[str, Any]) -> None:
    adb.save_applied(serial, data)


def require_backup(serial: str, probe: Optional[Dict[str, Any]] = None):
    folder, meta = adb.latest_backup(serial)
    if not folder or not meta:
        ui.die("no backup for this phone. Run `python tools/phone.py backup` first.")
    if probe is not None:
        recorded = meta.get("probe") or {}
        recorded_fingerprint = str(recorded.get("fingerprint", "")).strip()
        current_fingerprint = str(probe.get("fingerprint", "")).strip()
        if not recorded_fingerprint:
            ui.die("the newest backup has no build fingerprint. Run `python tools/phone.py backup` again.")
        if recorded_fingerprint != current_fingerprint:
            ui.die(
                "the newest backup is from a different build. An OTA may have changed the package "
                "list; run `python tools/phone.py backup` again before changing anything."
            )
    return folder, meta


def guard_writable(serial: str) -> Dict[str, Any]:
    """Refuse to change packages on a TV, a managed phone, a multi-user phone or old Android."""
    probe = adb.probe_device(serial)
    if probe["is_tv"]:
        ui.die("this is an Android TV/box. Use https://cleanyour.tv instead.")
    if probe["managed"] is None:
        ui.die(
            "cannot read the device policy (dumpsys device_policy). Refusing to change packages on an "
            "unknown device state. Reconnect the USB cable and run `python tools/phone.py doctor`."
        )
    if probe["managed"]:
        ui.die("this phone has a device/profile owner (work or MDM). Changing packages can break policy.")
    if probe.get("users") is None:
        ui.die("cannot read `pm list users`. Refusing to change packages while the user list is unknown.")
    if probe["users"] > 1:
        ui.die(
            "this phone has more than one Android user (work profile, guest or clone). `pm disable-user "
            "--user 0` can still affect shared packages; remove the extra user or stop here."
        )
    refusal = ui.android_refusal(int(probe.get("sdk") or 0))
    if refusal:
        ui.die(refusal)
    return probe


def guard_android_version(serial: str) -> None:
    """Refuse a write on Android 5 or older (`enable`, `restore`: they skip `guard_writable`).

    An unreadable version does not block these undo paths: re-enabling is the safe direction.
    """
    try:
        sdk = silence.phone_sdk(serial)
    except adb.AdbError:
        sdk = 0
    if sdk > 0 and ui.android_refusal(sdk):
        ui.die(ui.android_refusal(sdk))


def guard_roles(serial: str, probe: Dict[str, Any]) -> tuple:
    """Read and validate the critical role holders before any package change.

    Fails closed: if a role, the keyboard or the enabled state of a holder cannot be read, no
    package is disabled. An empty role is treated as an already-broken phone, not as permission.
    """
    try:
        holders, supported = adb.role_holders(serial, sdk=probe.get("sdk"))
    except adb.AdbError as exc:
        ui.die(f"cannot read the current role holders: {exc}. Refusing to change packages.")
    try:
        ime = adb.read_default_ime(serial)
    except adb.AdbError as exc:
        ui.die(f"cannot read the current keyboard: {exc}. Refusing to change packages.")
    if not ime:
        ui.die(
            "cannot determine the current keyboard (default_input_method is empty). Refusing to change "
            "packages. Set a keyboard, then retry."
        )

    enabled = adb.package_set(serial, "-e")
    missing = adb.missing_roles(holders, bool(probe.get("telephony")))
    if missing and not supported:
        ui.die(
            "cannot read the current " + ", ".join(missing) + " app on this Android version (no `cmd role`). "
            "Refusing to change packages: an unknown " + ", ".join(missing) + " app could be turned off."
        )
    if missing:
        ui.die(
            "cannot determine the current " + ", ".join(missing) + " app. The phone may already be "
            "broken; fix it before changing packages."
        )

    for role in ("DIALER", "SMS", "HOME"):
        for package in holders.get(role, []):
            if package not in enabled:
                ui.die(
                    f"the current {role} app {package} is disabled. Re-enable it before changing "
                    "packages; otherwise a batch could leave the phone without it."
                )
    if ime not in enabled:
        ui.die(f"the current keyboard {ime} is disabled. Re-enable it before changing packages.")
    if not supported:
        print(
            f"note: role holders were read from {_roles_source_text()}.",
            file=sys.stderr,
        )
    return holders, ime


def role_block_reason(
    serial: str,
    package: str,
    holders: Optional[Dict[str, List[str]]] = None,
    ime: Optional[str] = None,
) -> Optional[str]:
    if holders is None or ime is None:
        holders, ime = guard_roles(serial, adb.probe_device(serial))
    return profiles.role_conflict(package, holders, ime)


def disable_one(
    serial: str,
    package: str,
    meta: Dict[str, Any],
    applied: Dict[str, Any],
    why: str = "manual",
    profile: Optional[str] = None,
    holders: Optional[Dict[str, List[str]]] = None,
    ime: Optional[str] = None,
    never: Optional[set] = None,
    done: Optional[List[str]] = None,
    journal_baseline: bool = False,
) -> bool:
    """Disable one package after the guards; journal it before the post-check.

    `journal_baseline=True` (bisect, reapply): a package already in the journal was enabled before
    this tool first disabled it, so its journal entry is the baseline and the "enabled in the
    backup" check is skipped. The package must still be in the backup (enabled or disabled), so a
    stale entry for a reinstalled package is refused. Every other guard still applies.
    """
    if not adb.valid_package(package):
        ui.die(f"invalid package name: {package!r}")
    protected_reason = protected.reason(package)
    if protected_reason:
        ui.die(f"refusing {package}: protected ({protected_reason})")
    if never and package in never:
        ui.die(f"refusing {package}: the matching profile marks it as never-touch.")

    previous = applied.get("packages", {}).get(package)
    in_backup = package in set(meta.get("enabled", [])) | set(meta.get("disabled", []))
    # A stale journal entry (package uninstalled and reinstalled since the backup) is no baseline.
    from_journal = journal_baseline and isinstance(previous, dict) and in_backup
    if not from_journal and package not in set(meta.get("enabled", [])):
        if package in set(meta.get("disabled", [])):
            print(f"SKIP {package}: already disabled at backup time")
            return False
        ui.die(f"refusing {package}: it was not installed and enabled in the backup. Run `phone.py backup` again.")

    if package in adb.package_set(serial, "-d"):
        print(f"SKIP {package}: already disabled")
        return False

    block = role_block_reason(serial, package, holders, ime)
    if block:
        ui.die(f"refusing {package}: {block}. Set a replacement first, then re-check the roles.")

    result = adb.adb_run(["shell", f"pm disable-user --user 0 {package}"], serial=serial)
    output = (result.stdout + "\n" + result.stderr).strip()
    if "SecurityException" in output or re.search(r"(?im)^\s*(error|exception)", output):
        ui.die(f"pm disable-user refused {package}: {output or 'no output'}"
               + brand_text.refusal_hint_for(serial, output))

    # Record before the post-check. If adb succeeds and the next query fails, restore must still
    # know that this package may have been disabled.
    applied.setdefault("packages", {})[package] = {
        "at": adb.now(),
        "why": why,
        "profile": profile or "",
        # A journal baseline keeps the backup of the session that first disabled the package.
        "backup": str(previous.get("backup", "")) if from_journal else str(meta.get("timestamp", "")),
    }
    save_applied(serial, applied)
    if done is not None:
        done.append(package)
    print(f"DISABLED {package}")

    if package not in adb.package_set(serial, "-d"):
        ui.die(f"pm disable-user reported success but {package} is not disabled. It is recorded; run restore.")
    return True


def rollback_batch(serial: str, packages: List[str], applied: Dict[str, Any]) -> None:
    """Best-effort re-enable of the packages a failed batch disabled."""
    for package in packages:
        try:
            if package in adb.package_set(serial, "-d"):
                enable_one(serial, package, applied)
            else:
                applied.setdefault("packages", {}).pop(package, None)
                save_applied(serial, applied)
        except BaseException as exc:  # keep trying the rest, then report
            print(f"ROLLBACK FAILED {package}: {exc}", file=sys.stderr)


def apply_rows(
    serial: str,
    probe: Dict[str, Any],
    profile: Dict[str, Any],
    rows: List[Dict[str, str]],
    meta: Dict[str, Any],
    batch_size: int = 5,
    journal_baseline: bool = False,
    never: Optional[set] = None,
) -> int:
    """Disable rows in small batches, re-check roles and verify after every batch.

    Shared by `apply`, `wizard` and `reapply` so every path keeps the same rollback and
    verification rules. `reapply` passes `journal_baseline=True` (rows come from the journal), the
    never list of every matching profile, and a `profile` per row to keep the journal's own.
    """
    if batch_size < 1:
        ui.die("batch size must be at least 1")
    if batch_size > 5:
        ui.die("batch size cannot exceed 5: verify the phone between batches")
    applied = load_applied(serial)
    if never is None:
        never = profiles.never_packages(profile)
    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        # Roles can move between batches; re-read them before every batch.
        holders, ime = guard_roles(serial, probe)
        done: List[str] = []
        failed = False
        try:
            for row in batch:
                disable_one(
                    serial,
                    row["package"],
                    meta,
                    applied,
                    why=row.get("why", ""),
                    profile=row.get("profile") or profile.get("id"),
                    holders=holders,
                    ime=ime,
                    never=never,
                    done=done,
                    journal_baseline=journal_baseline,
                )
            result = checks.verify_checks(serial)
            checks.print_checks(result)
            if checks.has_failures(result):
                failed = True
        except BaseException:
            rollback_batch(serial, done, applied)
            raise
        if failed:
            rollback_batch(serial, done, applied)
            ui.die("verification failed after batch; the batch was re-enabled. Stop and investigate.")
    return len(rows)


def enable_one(serial: str, package: str, applied: Dict[str, Any], record: bool = True) -> bool:
    if not adb.valid_package(package):
        ui.die(f"invalid package name: {package!r}")
    result = adb.adb_run(["shell", f"pm enable {package}"], serial=serial)
    output = (result.stdout + "\n" + result.stderr).strip()
    if "SecurityException" in output or re.search(r"(?im)^\s*(error|exception)", output):
        ui.die(f"pm enable refused {package}: {output or 'no output'}")
    if package not in adb.package_set(serial, "-e"):
        ui.die(f"pm enable did not enable {package}. Output: {output or 'no output'}")
    if record:
        applied.setdefault("packages", {}).pop(package, None)
        save_applied(serial, applied)
    print(f"ENABLED {package}")
    return True


def cmd_doctor(args: argparse.Namespace) -> int:
    if not adb.ADB:
        print("ADB ......... not found")
        print("")
        print("Install Android SDK Platform-Tools, add it to PATH, or set ADB to the full path")
        print("of the adb executable. Then run this command again.")
        return 2
    print(f"ADB ......... {adb.ADB}")
    try:
        version = adb.adb_run(["version"])
        first = (version.stdout or version.stderr).splitlines()
        print(f"ADB version . {first[0] if first else 'unknown'}")
        found = adb.devices()
    except adb.AdbError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Devices ..... {adb.format_devices(found)}")
    if not found:
        print("")
        print("Run: cleanyourphone connect --qr (Android 11+) or cleanyourphone connect --usb")
        return 2
    try:
        serial = adb.pick_serial(args.serial)
    except adb.AdbError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    probe = adb.probe_device(serial)
    print("")
    print(f"Device ...... {probe['brand']} {probe['model']} ({probe['device']})")
    print(f"Android ..... {probe['android']} (SDK {probe['sdk']})")
    print(f"Build ....... {probe['build']}")
    print(f"Fingerprint . {probe['fingerprint']}")
    print(f"Bootloader .. {probe['verified_boot'] or '?'} (locked={probe['flash_locked'] or '?'})")
    managed = probe["managed"]
    print(f"Managed ..... {'unknown (cannot read device policy)' if managed is None else ('yes' if managed else 'no')}")
    users = probe.get("users")
    print(f"Users ....... {users if users is not None else 'unknown (cannot read pm list users)'}")
    print(f"Telephony ... {'yes' if probe['telephony'] else 'no'}")
    battery = probe["battery"]
    print(f"Battery ..... {battery.get('level', '?')}%")

    try:
        folder, meta = adb.latest_backup(serial)
        print(f"Backup ...... {folder if folder else 'none (run: python tools/phone.py backup)'}")
    except adb.UnknownDeviceError:
        folder, meta = None, None
        print("Backup ...... unknown (cannot identify this phone over Wi-Fi; connect by USB once)")
    try:
        search = _bisect().doctor_line(serial)
    except (adb.AdbError, adb.StateError) as exc:
        search = f"unreadable ({exc})"
    if search:
        print(f"Bisect ...... {search}")
    try:
        came_back = _upkeep().doctor_lines(serial, probe)
    except (adb.AdbError, adb.StateError) as exc:
        came_back = [f"Turned on .. unreadable ({exc})"]
    for line in came_back:
        print(line)

    profile_error = ""
    try:
        loaded = profiles.load_profiles(strict=True)
    except ValueError as exc:
        profile_error = str(exc)
        loaded = profiles.load_profiles()
    exact = [p for p in loaded if not p.get("generic") and profiles.profile_matches(p, probe)]
    device_profiles = [p for p in exact if profiles.verification_level(p) == "device"]
    documented = [p["id"] for p in exact if profiles.verification_level(p) == "documented"]
    matches = [p["id"] for p in device_profiles]
    auto = [p["id"] for p in device_profiles if profiles.build_matches(p, probe)]
    references = [p["id"] for p in loaded if p.get("generic") and profiles.profile_matches(p, probe)]
    references += [p["id"] for p in device_profiles if not profiles.build_matches(p, probe)]
    print(f"Profiles .... {', '.join(matches) if matches else 'none exact (classify manually)'}")
    if documented:
        print(f"Documented .. {', '.join(documented)} (ask per package; no auto-apply)")
    print(f"Auto-apply .. {', '.join(auto) if auto else 'none (use plan + disable)'}")
    if references:
        print(f"Reference ... {', '.join(sorted(set(references)))} (not auto-applicable)")

    warnings = []
    if profile_error:
        warnings.append(f"Profile error: {profile_error}")
    if probe["is_tv"]:
        warnings.append("This is an Android TV/box. Use https://cleanyour.tv instead.")
    if managed is None:
        warnings.append("Cannot read the device policy. Do not change packages; reconnect and retry.")
    elif managed:
        warnings.append("Device/profile owner detected. Stop: this is a managed phone.")
    if users is None:
        warnings.append("Cannot read `pm list users`. Do not change packages while it is unknown.")
    elif users > 1:
        warnings.append("More than one Android user (work profile, guest or clone). Stop and ask.")
    if folder and meta:
        recorded_fingerprint = str((meta.get("probe") or {}).get("fingerprint", "")).strip()
        if not recorded_fingerprint:
            warnings.append("The newest backup has no build fingerprint. Run `backup` again before changing packages.")
        elif recorded_fingerprint != probe["fingerprint"]:
            warnings.append("The newest backup is from a different build. Run `backup` again before changing packages.")
    if search:
        warnings.append("A search for what broke is in progress. Resume: `bisect status`; stop: `bisect abort`.")
    refusal = ui.android_refusal(int(probe["sdk"] or 0))
    if refusal:
        warnings.append(refusal[:1].upper() + refusal[1:])
    elif probe["sdk"] < ui.TESTED_SDK:
        warnings.append(ui.ANDROID_6_7_LABEL + ". Check every app before changing anything.")
    if 0 < probe["sdk"] < 30:
        warnings.append(ui.USB_HINT)
    if probe["flash_locked"] == "0" or probe["verified_boot"] not in ("green", ""):
        warnings.append("Bootloader unlocked or custom ROM. Debloating works, but banking/DRM may be affected.")
    level = battery.get("level")
    if isinstance(level, int) and level < 30:
        warnings.append("Battery below 30%. Charge before the reboot.")
    if not matches and not documented:
        warnings.append("No exact profile. Classify every package manually and ask before each one.")
    elif documented and not matches:
        warnings.append("Only documented profiles match. Use `plan` and ask before every package; no auto-apply.")
    elif matches and not auto:
        warnings.append("An exact profile exists but not for this build. Use `plan` and disable one by one.")
    try:
        brand_props = {brand_text.XIAOMI_PROP: adb.getprop(serial, brand_text.XIAOMI_PROP)}
    except adb.AdbError:
        brand_props = {}
    for hint in brand_text.brand_hints(probe, brand_props):
        print(f"HINT: {hint['message']} Next: {hint['next']}")
    if warnings:
        print("")
        for warning in warnings:
            print(f"WARNING: {warning}")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    probe = adb.probe_device(serial)
    profile_error = ""
    try:
        loaded = profiles.load_profiles(strict=True)
    except ValueError as exc:
        profile_error = str(exc)
        loaded = profiles.load_profiles()
    exact = [p for p in loaded if not p.get("generic") and profiles.profile_matches(p, probe)]
    device_profiles = [p for p in exact if profiles.verification_level(p) == "device"]
    probe["profile_error"] = profile_error
    try:
        probe["device_key"] = adb.device_key(serial)
    except adb.AdbError:
        probe["device_key"] = None
    probe["unlocked"] = adb.owner_unlocked(serial, probe.get("sdk"))
    probe["profiles"] = [p["id"] for p in device_profiles]
    probe["documented_profiles"] = [p["id"] for p in exact if profiles.verification_level(p) == "documented"]
    probe["auto_apply_profiles"] = [p["id"] for p in device_profiles if profiles.build_matches(p, probe)]
    reference = [p["id"] for p in loaded if p.get("generic") and profiles.profile_matches(p, probe)]
    reference += [p["id"] for p in device_profiles if not profiles.build_matches(p, probe)]
    probe["reference_profiles"] = sorted(set(reference))
    if args.json:
        ui.print_json(probe)
        return 0
    print(f"Device ...... {probe['brand']} {probe['model']} ({probe['device']})")
    print(f"Manufacturer  {probe['manufacturer']}")
    print(f"Android ..... {probe['android']} (SDK {probe['sdk']})")
    print(f"Build ....... {probe['build']}")
    print(f"Fingerprint . {probe['fingerprint']}")
    print(f"Security .... {probe['security_patch'] or '?'}")
    print(f"Bootloader .. {probe['verified_boot'] or '?'} (locked={probe['flash_locked'] or '?'})")
    managed = probe["managed"]
    print(f"Managed ..... {'unknown (cannot read device policy)' if managed is None else ('yes' if managed else 'no')}")
    users = probe.get("users")
    print(f"Users ....... {users if users is not None else 'unknown (cannot read pm list users)'}")
    print(f"Telephony ... {'yes' if probe['telephony'] else 'no'}")
    print(f"Battery ..... {probe['battery'].get('level', '?')}%")
    print(f"Profiles .... {', '.join(probe['profiles']) if probe['profiles'] else 'none exact'}")
    if probe["documented_profiles"]:
        print(f"Documented .. {', '.join(probe['documented_profiles'])} (ask per package; no auto-apply)")
    print(
        "Auto-apply .. "
        + (", ".join(probe["auto_apply_profiles"]) if probe["auto_apply_profiles"] else "none (use plan + disable)")
    )
    if probe["reference_profiles"]:
        print(f"Reference ... {', '.join(probe['reference_profiles'])} (not auto-applicable)")
    if probe["is_tv"]:
        print("WARNING: Android TV/box. Use https://cleanyour.tv instead.")
    if managed is None:
        print("WARNING: cannot read device policy. Do not change packages until it reads cleanly.")
    elif managed:
        print("WARNING: managed phone (device/profile owner). Stop.")
    if users is None:
        print("WARNING: cannot read `pm list users`. Do not change packages while it is unknown.")
    elif users > 1:
        print("WARNING: more than one Android user (work profile/guest). Stop and ask.")
    if profile_error:
        print(f"WARNING: profile error: {profile_error}")
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    # Identify the phone before writing anything: `latest_backup` matches backups by this key, so
    # a backup made over USB still counts after reconnecting over Wi-Fi.
    device_key = adb.device_key(serial)
    probe = adb.probe_device(serial)
    # Read the journal before writing anything, so a corrupt journal leaves no partial backup.
    # Packages this tool had changed at backup time: `restore --from-backup` still treats them as ours.
    journal = load_applied(serial)
    journal_disabled = sorted(journal.get("packages", {}))
    journal_silenced = sorted(journal.get("silenced", {}))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = adb.BACKUP_DIR / f"{stamp}_{adb.slug(probe['brand'] + '-' + probe['model'])}"
    folder.mkdir(parents=True, exist_ok=True)

    commands = {
        "packages.txt": "pm list packages -f",
        "disabled.txt": "pm list packages -d",
        "enabled.txt": "pm list packages -e",
        "system.txt": "pm list packages -s",
        "user.txt": "pm list packages -3",
        "getprop.txt": "getprop",
        "settings-global.txt": "settings list global",
        "settings-secure.txt": "settings list secure",
        "settings-system.txt": "settings list system",
        "role-dialer.txt": "cmd role get-role-holders android.app.role.DIALER",
        "role-sms.txt": "cmd role get-role-holders android.app.role.SMS",
        "role-home.txt": "cmd role get-role-holders android.app.role.HOME",
        "role-emergency.txt": "cmd role get-role-holders android.app.role.EMERGENCY",
        "ime.txt": "ime list -s",
        "home.txt": "cmd package query-activities -a android.intent.action.MAIN -c android.intent.category.HOME",
        "device-policy.txt": "dumpsys device_policy",
        "battery.txt": "dumpsys battery",
        "users.txt": "pm list users",
    }
    for name, command in commands.items():
        try:
            result = adb.adb_run(["shell", command], serial=serial)
            text = result.stdout
            if result.stderr.strip():
                text += "\n# stderr:\n" + result.stderr
        except adb.AdbError as exc:
            text = f"# ERROR: {exc}\n"
        if name == "getprop.txt":
            text = adb.redact_getprop(text)
        (folder / name).write_text(text, encoding="utf-8", errors="replace")

    enabled = adb.package_set(serial, "-e")
    disabled = adb.package_set(serial, "-d")
    system = adb.package_set(serial, "-s")
    user = adb.package_set(serial, "-3")
    try:
        holders, roles_supported = adb.role_holders(serial)
    except adb.AdbError:
        holders, roles_supported = {}, False
    try:
        dns = adb.dns_status(serial)
    except adb.AdbError:
        dns = None
    # One `dumpsys package` read (large output); a failure must not stop the backup.
    sdk = int(probe.get("sdk") or 0)
    try:
        notifications = adb.notification_grants(serial, sdk=sdk)
    except adb.AdbError as exc:
        notifications = {}
        ui.warn(f"cannot read notification permissions ({exc}); this backup does not record them")
    else:
        if sdk >= silence.MIN_SDK and not notifications:
            ui.warn(
                "`dumpsys package` listed no notification permission for any app; this backup does "
                "not record them, so `silence` will ask for a new backup"
            )
    meta = {
        "timestamp": stamp,
        "serial": serial,
        "device_key": device_key,
        "probe": probe,
        "enabled": sorted(enabled),
        "disabled": sorted(disabled),
        "system": sorted(system),
        "user": sorted(user),
        "roles": holders,
        "roles_supported": roles_supported,
        "ime": adb.default_ime(serial),
        "home": adb.home_activities(serial),
        "managed": probe["managed"],
        "dns": dns,
        "notifications": notifications,
        "journal_disabled": journal_disabled,
        "journal_silenced": journal_silenced,
    }
    adb.write_json(folder / "meta.json", meta)

    print(f"Backup written to {folder}")
    print(f"Packages: {len(enabled)} enabled, {len(disabled)} already disabled, {len(system)} system, {len(user)} user")
    if probe["managed"] is None:
        ui.warn("cannot read device policy: do not change packages until it reads cleanly")
    elif probe["managed"]:
        ui.warn("managed phone: do not change packages until the device/profile owner is removed")
    if probe.get("users") is None:
        ui.warn("cannot read `pm list users`: do not change packages while it is unknown")
    elif probe["users"] > 1:
        ui.warn("more than one Android user (work profile/guest): stop and ask before changing packages")
    if probe["is_tv"]:
        ui.warn("Android TV/box: use cleanyour.tv instead of this skill")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    all_packages = adb.package_set(serial)
    enabled = adb.package_set(serial, "-e")
    disabled = adb.package_set(serial, "-d")
    system = adb.package_set(serial, "-s")
    user = adb.package_set(serial, "-3")
    if args.state == "enabled":
        selected = enabled
    elif args.state == "disabled":
        selected = disabled
    elif args.state == "system":
        selected = system
    elif args.state == "user":
        selected = user
    else:
        selected = all_packages

    rows = []
    for package in sorted(selected):
        flags = []
        if package in system:
            flags.append("system")
        if package in user:
            flags.append("user")
        if package in disabled:
            flags.append("disabled")
        rows.append({"package": package, "flags": flags, "protected": protected.is_protected(package)})

    if args.json:
        ui.print_json(rows)
        return 0
    for row in rows:
        flags = (" [" + ",".join(row["flags"]) + "]") if row["flags"] else ""
        mark = "!" if row["protected"] else " "
        print(f"{mark} {row['package']}{flags}")
    return 0


def _roles_source_text() -> str:
    """What `adb.role_holders` actually read when `cmd role` could not answer."""
    if adb.last_role_source == "dumpsys role":
        return "`dumpsys role`"
    return "the older Android commands"


def cmd_roles(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    holders, supported = adb.role_holders(serial)
    ime = adb.default_ime(serial)
    home = adb.home_activities(serial)
    data = {
        "roles": holders,
        "roles_supported": supported,
        "ime": ime,
        "home_activities": home,
    }
    if args.json:
        ui.print_json(data)
        return 0
    print("Role holders" + ("" if supported else f" (read from {_roles_source_text()})"))
    for role in adb.ROLES:
        values = holders.get(role, [])
        print(f"  {role:<10} {', '.join(values) if values else '(none)'}")
    print(f"  {'KEYBOARD':<10} {ime or '(none)'}")
    print("HOME activities:")
    for component in home:
        print(f"  {component}")
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    try:
        profile = profiles.load_profile(args.profile)
    except KeyError as exc:
        ui.die(str(exc.args[0]) if exc.args else str(exc))
    errors = profiles.validate_profile(profile)
    if errors:
        ui.die("invalid profile:\n  " + "\n  ".join(errors))
    serial = adb.pick_serial(args.serial)
    probe = adb.probe_device(serial)
    matches = profiles.profile_matches(profile, probe)
    enabled = adb.package_set(serial, "-e")
    disabled = adb.package_set(serial, "-d")
    holders, ime = guard_roles(serial, probe)
    rows = profiles.classify(profile, enabled, disabled, holders, ime)
    auto = profiles.build_matches(profile, probe)
    verification = profiles.verification_level(profile)
    sdk = int(probe.get("sdk") or 0)
    for row in rows:
        name = catalog.entry_name(row["package"])
        if name:
            row["name"] = name

    if args.json:
        ui.print_json(
            {
                "profile": {k: v for k, v in profile.items() if k != "_path"},
                "match": matches,
                "verification": verification,
                "auto_apply": auto,
                "tested_android": sdk >= ui.TESTED_SDK,
                "rows": rows,
            }
        )
        return 0

    print(f"Profile: {profile.get('id')} ({profile.get('brand')} {profile.get('marketing_name') or profile.get('model')})")
    print(f"Phone:   {probe['brand']} {probe['model']} ({probe['device']}), Android {probe['android']}")
    if auto:
        auto_reason = "yes"
    elif verification != "device":
        auto_reason = "no - documented/reference profile (ask per package)"
    elif profile.get("auto_apply") is False:
        auto_reason = "no - family profile"
    else:
        auto_reason = "no - build not tested (use disable one by one after review)"
    print(f"Match:   {'yes' if matches else 'NO - this profile is for another model/firmware'}")
    print(f"Verification: {verification}")
    print(f"Auto-apply: {auto_reason}")
    if ui.MIN_WRITE_SDK <= sdk < ui.TESTED_SDK:
        print(f"Android: {ui.ANDROID_6_7_LABEL}; check each app before changing anything.")
    print("")
    for row in rows:
        label = f"{row['name']['en']} ({row['package']})" if row.get("name") else row["package"]
        print(f"{row['action']:<8} {label}")
        if row.get("why"):
            print(f"         why: {row['why']}")
        if row.get("breaks"):
            print(f"         breaks: {row['breaks']}")
        if row.get("reason"):
            print(f"         note: {row['reason']}")
    if not matches:
        print("")
        print("WARNING: do not apply this profile to this phone. Use it only as a reference.")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    try:
        profile = profiles.load_profile(args.profile)
    except KeyError as exc:
        ui.die(str(exc.args[0]) if exc.args else str(exc))
    errors = profiles.validate_profile(profile)
    if errors:
        ui.die("invalid profile:\n  " + "\n  ".join(errors))
    if profile.get("generic"):
        ui.die("a generic profile cannot be applied automatically. Use `plan` and `disable` after asking.")
    if profiles.verification_level(profile) != "device":
        ui.die(
            "this is a documented/reference profile: it has no tested disable list and cannot be "
            "applied automatically. Run `plan`, review every row, then use `disable` one package at a time."
        )
    if profile.get("auto_apply") is False:
        ui.die(
            "this is a family profile and is not auto-applicable. Run `plan`, review every row, "
            "then use `disable` one package at a time."
        )
    if args.batch_size < 1:
        ui.die("--batch-size must be at least 1")
    if args.batch_size > 5:
        ui.die("--batch-size cannot exceed 5: verify the phone between batches")

    serial = adb.pick_serial(args.serial)
    probe = guard_writable(serial)
    if not profiles.profile_matches(profile, probe):
        ui.die(f"profile {profile.get('id')} does not match this phone ({probe['brand']} {probe['model']})")
    if not profiles.build_matches(profile, probe):
        tested = ", ".join(
            sorted({str(entry.get("build", "")) for entry in profile.get("tested", []) if entry.get("build")})
        )
        ui.die(
            f"profile {profile.get('id')} was tested on build(s) {tested or '(none)'}; this phone is "
            f"{probe.get('build') or '(unknown)'} ({probe.get('fingerprint') or 'no fingerprint'}). "
            "Auto-apply is refused after an OTA. Run `plan`, review the diff, then use `disable` one at a time."
        )
    folder, meta = require_backup(serial, probe)
    enabled = adb.package_set(serial, "-e")
    disabled = adb.package_set(serial, "-d")
    holders, ime = guard_roles(serial, probe)
    rows = profiles.classify(profile, enabled, disabled, holders, ime)
    to_apply = [row for row in rows if row["action"] == "DISABLE"]

    if not to_apply:
        print("Nothing to disable: every 'disable' entry is blocked, missing or already disabled.")
        return 0

    print(f"Profile {profile.get('id')} on {probe['brand']} {probe['model']}; backup {folder}")
    for row in to_apply:
        print(f"  {'WOULD DISABLE' if not args.yes else 'DISABLE'} {row['package']}")
    if not args.yes:
        print("")
        print("Dry run. Re-run with --yes to apply, or use `disable <package>` one at a time.")
        return 0

    apply_rows(serial, probe, profile, to_apply, meta, args.batch_size)
    print("")
    print(f"Done. {len(to_apply)} packages disabled. Undo: cleanyourphone restore")
    return 0


def cmd_disable(args: argparse.Namespace) -> int:
    if len(args.packages) > 5:
        ui.die("at most 5 packages per batch. Run `verify` between batches.")
    serial = adb.pick_serial(args.serial)
    probe = guard_writable(serial)
    holders, ime = guard_roles(serial, probe)
    _, meta = require_backup(serial, probe)
    never = profiles.never_for_phone(probe)
    applied = load_applied(serial)
    batch = list(dict.fromkeys(args.packages))
    done: List[str] = []
    failed = False
    try:
        for package in batch:
            disable_one(
                serial,
                package,
                meta,
                applied,
                holders=holders,
                ime=ime,
                never=never,
                done=done,
            )
        result = checks.verify_checks(serial)
        checks.print_checks(result)
        if checks.has_failures(result):
            failed = True
    except BaseException:
        rollback_batch(serial, done, applied)
        raise
    if failed:
        rollback_batch(serial, done, applied)
        ui.die("verification failed after the batch; the batch was re-enabled. Stop and investigate.")
    return 0


def cmd_silence(args: argparse.Namespace) -> int:
    """Revoke the notification permission (Android 13+) with the same guards as `disable`."""
    if len(args.packages) > 5:
        ui.die("at most 5 packages per batch. Run `verify` between batches.")
    for package in args.packages:
        if not adb.valid_package(package):
            ui.die(f"invalid package name: {package!r}")
    serial = adb.pick_serial(args.serial)
    probe = guard_writable(serial)
    batch = list(dict.fromkeys(args.packages))
    if int(probe.get("sdk") or 0) < silence.MIN_SDK:
        ui.die(silence.unsupported_message(batch))
    holders, ime = guard_roles(serial, probe)
    alarms = silence.alarm_packages(serial)
    _, meta = require_backup(serial, probe)
    never = profiles.never_for_phone(probe)
    applied = load_applied(serial)
    done: List[str] = []
    failed = ""
    try:
        for package in batch:
            silence.silence_one(
                serial, package, meta, applied, holders=holders, ime=ime, done=done, never=never, alarms=alarms
            )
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
    if done:
        print(f"Done. {len(done)} app(s) silenced. Undo: cleanyourphone unsilence <package> or cleanyourphone restore")
    return 0


def cmd_unsilence(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    if silence.phone_sdk(serial) < silence.MIN_SDK:
        ui.die(silence.unsupported_message(list(dict.fromkeys(args.packages))))
    applied = load_applied(serial)
    for package in dict.fromkeys(args.packages):
        if package not in (applied.get("silenced") or {}):
            print(f"NOTE: {package} was not silenced by CleanYourPhone; turning its notifications on anyway.")
        silence.unsilence_one(serial, package, applied)
    return 0


def cmd_enable(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    guard_android_version(serial)
    applied = load_applied(serial)
    for package in args.packages:
        enable_one(serial, package, applied)
    return 0


def _restore_backup_dns(serial: str, meta: Dict[str, Any]) -> None:
    dns = meta.get("dns")
    if isinstance(dns, dict):
        mode, specifier = extra.apply_dns(serial, dns)
        print(f"DNS restored to mode={mode}" + (f" specifier={specifier}" if specifier else ""))
        return
    try:
        extra.restore_dns(serial)
    except adb.UnknownDeviceError:
        print("This backup has no Private DNS state and the DNS record cannot be read; leaving Private DNS alone.")


def _backup_regrant_candidates(
    serial: str, meta: Dict[str, Any], probe: Dict[str, Any]
) -> Tuple[List[str], str]:
    """Apps whose notifications were on at backup time (or silenced by this tool) and are off now.

    Returns (packages, read error). One full `dumpsys package` read; a failure is reported, not
    raised, so the package enables still go ahead.
    """
    if int(probe.get("sdk") or 0) < silence.MIN_SDK:
        return [], ""
    recorded = meta.get("notifications")
    ours = meta.get("journal_silenced")
    granted_then = {pkg for pkg, value in recorded.items() if value is True} if isinstance(recorded, dict) else set()
    if isinstance(ours, list):
        granted_then |= {pkg for pkg in ours if isinstance(pkg, str)}
    if not granted_then:
        return [], ""
    try:
        current = adb.notification_grants(serial, sdk=int(probe["sdk"]))
    except adb.AdbError as exc:
        return [], str(exc)
    return sorted(pkg for pkg in granted_then if current.get(pkg) is False and adb.valid_package(pkg)), ""


def _restore_from_backup(
    serial: str, folder: str, dry_run: bool = False, confirmed: bool = False
) -> int:
    """Recover when the undo journal is missing: compare the backup baseline with the phone."""
    backup = Path(folder).expanduser()
    meta = adb.read_json(backup / "meta.json", None)
    if not isinstance(meta, dict):
        ui.die(f"no readable meta.json in backup: {backup}")
    baseline = meta.get("disabled")
    if not isinstance(baseline, list):
        ui.die("this backup has no pre-session disabled list; use docs/RESTORE.md and restore manually")
    backup_probe = meta.get("probe")
    if not isinstance(backup_probe, dict):
        ui.die("this backup has no phone metadata; refusing to restore from it")
    backup_fingerprint = str(backup_probe.get("fingerprint", "")).strip()
    if not backup_fingerprint:
        ui.die("this backup has no build fingerprint; cannot prove it belongs to this phone")

    probe = adb.probe_device(serial)
    if backup_fingerprint != str(probe.get("fingerprint", "")).strip():
        ui.die("this backup is from a different build or phone; refusing to restore from it")

    # Packages this tool had disabled when the backup was made are ours to enable, not baseline.
    ours = meta.get("journal_disabled")
    if isinstance(ours, list):
        baseline = [package for package in baseline if package not in set(ours)]
    current = adb.package_set(serial, "-d")
    candidates = sorted(current - set(baseline))
    regrant, read_error = _backup_regrant_candidates(serial, meta, probe)
    print(f"Backup: {backup}")
    print(f"Phone:  {probe['brand']} {probe['model']} ({probe['device']})")
    print(f"Baseline disabled: {len(baseline)} package(s)")
    if read_error:
        ui.warn(
            f"cannot read notification permissions ({read_error}); notifications are not turned back "
            "on by this run. Re-run it later."
        )
    unread = ["notification permissions could not be read"] if read_error else []
    if not candidates and not regrant:
        print("No package is disabled now that was enabled at backup time.")
        if not dry_run and confirmed:
            _restore_backup_dns(serial, meta)
            if unread:
                ui.die("restore from backup is incomplete: " + unread[0] + ". Re-run it.")
        return 0

    if regrant:
        print("Apps with notifications off now but on at backup time:")
        for package in regrant:
            print(f"  {package}")
    if candidates:
        print("Packages disabled now but not at backup time:")
        for package in candidates:
            print(f"  {package}")
    print("")
    if dry_run or not confirmed:
        extra.preview_restore_dns(serial, meta.get("dns") if isinstance(meta.get("dns"), dict) else None)
        print(
            "Dry run. Review the list, then re-run with --yes to turn these notifications back on "
            "and enable these packages."
        )
        return 0
    _bisect().end_by_restore(serial)

    try:
        applied: Optional[Dict[str, Any]] = load_applied(serial)
    except adb.UnknownDeviceError:
        applied = None
        print(
            "Notice: this phone cannot be identified over Wi-Fi, so the re-enabled packages are not "
            "recorded in the undo journal. The phone itself is restored."
        )
    # A refused grant must not stop the package enables: collect it and report at the end.
    still_off = [
        package
        for package in regrant
        if not silence.try_unsilence(
            serial, package, applied if applied is not None else {}, record=applied is not None
        )
    ]
    for package in candidates:
        if applied is None:
            enable_one(serial, package, {}, record=False)
        else:
            enable_one(serial, package, applied)
    still_disabled = sorted(package for package in candidates if package in adb.package_set(serial, "-d"))
    if still_disabled:
        ui.die(
            "restore from backup is incomplete; still disabled: "
            + ", ".join(still_disabled)
            + (("; still silenced: " + ", ".join(still_off)) if still_off else "")
            + ". Re-run or enable them manually, then verify."
        )

    _restore_backup_dns(serial, meta)
    if still_off or unread:
        ui.die(
            "restore from backup is incomplete; "
            + "; ".join((["still silenced: " + ", ".join(still_off)] if still_off else []) + unread)
            + ". The packages were re-enabled. Re-run it, or run `cleanyourphone unsilence <package>`."
        )
    print("Restore from backup complete. Run `cleanyourphone verify` and test calls, SMS, keyboard and Home.")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    guard_android_version(serial)
    from_backup = getattr(args, "from_backup", None)
    if from_backup:
        return _restore_from_backup(
            serial,
            from_backup,
            getattr(args, "dry_run", False),
            getattr(args, "yes", False),
        )
    applied = load_applied(serial)
    packages = sorted(applied.get("packages", {}))
    silenced = sorted(applied.get("silenced", {}))
    if not packages and not silenced:
        print("Nothing to restore: no package was disabled by this tool.")
        print(
            "If you made changes in an older session or over another connection, run "
            "`cleanyourphone restore --from-backup <backup-folder>`."
        )
        if not args.dry_run:
            # A search can still be open with an empty journal (its culprit moved to `kept`).
            _bisect().end_by_restore(serial)
            extra.restore_dns(serial)
        else:
            extra.preview_restore_dns(serial)
            print("Dry run. Nothing changed.")
        return 0
    # Notifications first, then packages: a disabled app's permission can still be granted back.
    # A refused or unreadable grant never stops the package enables; it is reported at the end.
    still_off: List[str] = []  # could not be undone: journal entry kept, restore incomplete
    keep: List[str] = []  # installed but the permission is not listed: journal entry kept
    if silenced:
        installed = adb.package_set(serial, "-e") | adb.package_set(serial, "-d")
        for package in silenced:
            if package not in installed:
                print(f"SKIP {package}: not installed")
                continue
            try:
                state = adb.notification_grant(serial, package)
            except (adb.AdbError, ValueError) as exc:
                print(f"error: cannot read the notification permission of {package}: {exc}", file=sys.stderr)
                still_off.append(package)
                continue
            if state is None:
                print(f"NOTE {package}: its notification permission is not listed; keeping its record")
                keep.append(package)
                continue
            if state is True:
                print(f"SKIP {package}: not silenced")
                continue
            if args.dry_run:
                print(f"WOULD UNSILENCE {package}")
                continue
            if not silence.try_unsilence(serial, package, applied, record=False):
                still_off.append(package)
    disabled = adb.package_set(serial, "-d")
    for package in packages:
        if package not in disabled:
            print(f"SKIP {package}: not disabled")
            continue
        if args.dry_run:
            print(f"WOULD ENABLE {package}")
            continue
        enable_one(serial, package, applied, record=False)
    if args.dry_run:
        extra.preview_restore_dns(serial)
        print("Dry run. Nothing changed.")
        return 0
    _bisect().end_by_restore(serial, applied)

    silenced_records = applied.get("silenced", {})
    applied["silenced"] = {package: silenced_records[package] for package in still_off + keep}
    still_disabled = sorted(package for package in packages if package in adb.package_set(serial, "-d"))
    if still_disabled:
        save_applied(serial, applied)
        ui.die(
            "restore is incomplete; still disabled: "
            + ", ".join(still_disabled)
            + (("; still silenced: " + ", ".join(still_off)) if still_off else "")
            + ". The record was kept. Re-run restore or enable them manually, then verify."
        )
    extra.restore_dns(serial)
    applied["packages"] = {}
    applied["restored_at"] = adb.now()
    save_applied(serial, applied)
    if still_off:
        ui.die(
            "restore is incomplete; still silenced: "
            + ", ".join(still_off)
            + ". The packages were re-enabled and the silenced record was kept. Re-run restore or run "
            "`cleanyourphone unsilence <package>`, then verify."
        )
    print("Restore complete. Run `python tools/phone.py verify` and test calls, SMS, keyboard and Home.")
    return 0


SEARCH_NOTE = "NOTE: a search for what broke is in progress (cleanyourphone bisect status)"


def cmd_verify(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    try:
        # Apps a `bisect` search turned back on for a test are not "turned back on".
        under_test = _upkeep().under_test(serial)
    except (adb.AdbError, adb.StateError):
        under_test = None
    search_undone = {package for kind, package in under_test or () if kind == "disabled"}
    result = checks.verify_checks(serial, read_only=True, search_undone=search_undone)
    if args.json:
        ui.print_json(result)
    else:
        checks.print_checks(result)
    if under_test is not None:
        print(SEARCH_NOTE, file=sys.stderr if args.json else sys.stdout)
    return 1 if checks.has_failures(result) else 0


def ask_text(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        ui.die("cancelled; nothing changed")


def ask_yes_no(prompt: str, default: bool = False) -> bool:
    answer = ask_text(prompt).lower()
    if not answer:
        return default
    return answer in ("y", "yes", "s", "si", "sí")


def choose_profile(matches: List[Dict[str, Any]]) -> Dict[str, Any]:
    if len(matches) == 1:
        return matches[0]
    print("Matching profiles:")
    for index, profile in enumerate(matches, 1):
        name = profile.get("marketing_name") or profile.get("model") or profile["id"]
        print(f"  {index}. {profile['id']} - {name} ({profiles.verification_level(profile)})")
    while True:
        answer = ask_text(f"Choose 1-{len(matches)} [1]: ")
        if not answer:
            return matches[0]
        if answer.isdigit() and 1 <= int(answer) <= len(matches):
            return matches[int(answer) - 1]
        print("Enter a number from the list.")


def cmd_wizard(args: argparse.Namespace) -> int:
    """Guided path: detect, choose a profile, back up, review and apply with the same guards."""
    serial = adb.pick_serial(args.serial)
    probe = guard_writable(serial)
    print("CleanYourPhone wizard")
    print(f"Phone:  {probe['brand']} {probe['model']} ({probe['device']}), Android {probe['android']}")
    print(f"Build:  {probe['build'] or '?'}")
    print("")

    if args.profile:
        try:
            profile = profiles.load_profile(args.profile)
        except KeyError as exc:
            ui.die(str(exc.args[0]) if exc.args else str(exc))
        if profile.get("generic"):
            ui.die("the generic profile has no per-model package list. Use `plan` and `disable` manually.")
        if not profiles.profile_matches(profile, probe):
            ui.die(
                f"profile {profile.get('id')} does not match this phone. Run `cleanyourphone probe` "
                "and choose an exact profile."
            )
    else:
        loaded = profiles.load_profiles(strict=True)
        matches = [
            item for item in loaded
            if not item.get("generic") and profiles.profile_matches(item, probe)
        ]
        matches.sort(
            key=lambda item: (
                0 if profiles.verification_level(item) == "device" else 1,
                item["id"],
            )
        )
        if not matches:
            print("No exact profile for this phone.")
            print("Run `cleanyourphone probe` and `cleanyourphone plan --profile <id>`, or use SKILL.md.")
            return 1
        profile = choose_profile(matches)

    errors = profiles.validate_profile(profile)
    if errors:
        ui.die("invalid profile:\n  " + "\n  ".join(errors))
    verification = profiles.verification_level(profile)
    auto = profiles.build_matches(profile, probe)
    print(f"Profile:    {profile['id']} ({verification})")
    print("Match:      yes")
    print(f"Auto-apply: {'yes' if auto else 'no'}")
    if not auto:
        print("This build is not in `tested` (or the profile is documented). Every package is asked one by one.")
    print("")
    print("The wizard never uninstalls. It backs up first, refuses protected packages and role holders,")
    print("disables in batches of five and verifies after each batch.")
    print("")
    if not ask_yes_no("Create a backup now? [Y/n] ", default=True):
        print("Nothing changed. Run `cleanyourphone backup` when you are ready.")
        return 0
    rc = cmd_backup(argparse.Namespace(serial=args.serial))
    if rc != 0:
        return rc
    _folder, meta = require_backup(serial, probe)
    print("")

    enabled = adb.package_set(serial, "-e")
    disabled = adb.package_set(serial, "-d")
    holders, ime = guard_roles(serial, probe)
    rows = profiles.classify(profile, enabled, disabled, holders, ime)

    blocked = [row for row in rows if row["action"] == "BLOCKED"]
    if blocked:
        print("Blocked by the protected list or a role check:")
        for row in blocked:
            print(f"  {row['package']}: {row.get('reason') or 'protected or role holder'}")
        print("")
    for action in ("KEEP", "MISSING", "SKIP"):
        items = [row for row in rows if row["action"] == action]
        if items:
            print(f"{action}: {len(items)} package(s) not touched.")
    if any(row["action"] in ("KEEP", "MISSING", "SKIP") for row in rows):
        print("")

    selected: List[Dict[str, str]] = []
    batch_rows = [row for row in rows if row["action"] == "DISABLE"] if auto else []
    if batch_rows:
        print("Low-risk batch from the tested device profile:")
        for row in batch_rows:
            print(f"  {row['package']}  -  {row.get('why', '')}")
        print("")
        if ask_yes_no(f"Disable these {len(batch_rows)} packages? [y/N] "):
            selected.extend(batch_rows)
        print("")

    individual = [row for row in rows if row["action"] == "ASK"]
    if not auto:
        individual = [row for row in rows if row["action"] == "DISABLE"] + individual
    if individual:
        print("Review one by one. Nothing is disabled until the final confirmation.")
        for row in individual:
            print("")
            print(f"{row['package']}")
            if row.get("why"):
                print(f"  why: {row['why']}")
            if row.get("breaks"):
                print(f"  breaks: {row['breaks']}")
            if row["action"] == "DISABLE" and not auto:
                print("  note: this build is not in `tested`; review it as a manual change.")
            answer = ask_text("Disable? [y/N/q] ").lower()
            if answer in ("q", "quit"):
                break
            if answer in ("y", "yes", "s", "si", "sí"):
                selected.append(row)

    if not selected:
        print("")
        print("Nothing selected. Nothing changed.")
        return 0

    print("")
    print("Selected packages:")
    for row in selected:
        print(f"  {row['package']}")
    print("")
    if not ask_yes_no(f"Disable {len(selected)} packages now? [y/N] "):
        print("Nothing changed.")
        return 0
    apply_rows(serial, probe, profile, selected, meta, 5)
    print("")
    print(f"Done. {len(selected)} packages disabled. Undo: cleanyourphone restore")
    return 0


def cmd_connect(args: argparse.Namespace) -> int:
    method = "qr" if args.qr else "usb" if args.usb else "code" if args.code else "auto"
    return connect.run_connect(
        method,
        reporter=connect.Reporter(args.json),
        lang=connect_text.pick_lang(args.lang),
        timeout=args.timeout,
        open_browser=not (args.no_browser or args.json),
        write_file=not args.json,
        serial=args.serial or os.environ.get("ANDROID_SERIAL"),
    )


def _seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number of seconds: {text}") from None
    if not 0 < value <= 3600:
        raise argparse.ArgumentTypeError("timeout must be between 1 and 3600 seconds")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cleanyourphone",
        description="CleanYourPhone: safe Android debloat over ADB. Disable, never uninstall.",
    )
    parser.add_argument("--serial", help="ADB serial to use when more than one device is connected")
    parser.add_argument("--json", action="store_true", help="machine-readable output where supported")
    parser.add_argument("--version", action="version", version=f"CleanYourPhone {VERSION}")

    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="check adb, device, backup and profile match")
    doctor.set_defaults(func=cmd_doctor)

    connect_cmd = sub.add_parser("connect", help="connect a phone: Wi-Fi QR pairing or a guided USB check")
    how = connect_cmd.add_mutually_exclusive_group()
    how.add_argument("--qr", action="store_true", help="Wi-Fi pairing with a QR code (Android 11+)")
    how.add_argument("--usb", action="store_true", help="wait for a USB cable connection and explain problems")
    how.add_argument("--code", action="store_true", help="Wi-Fi pairing with the six-digit code (read from stdin)")
    connect_cmd.add_argument("--no-browser", action="store_true", help="do not open the page; print its path")
    connect_cmd.add_argument("--lang", choices=["en", "es"], help="language of the local page (default: system)")
    connect_cmd.add_argument("--timeout", type=_seconds, default=90.0, metavar="SECONDS",
                             help="seconds to wait for the phone (default 90)")
    connect_cmd.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                             help="newline-delimited JSON events")
    connect_cmd.add_argument("--serial", default=argparse.SUPPRESS, help="ADB serial of the phone to use")
    connect_cmd.set_defaults(func=cmd_connect)

    probe = sub.add_parser("probe", help="print model, Android version, fingerprint and state")
    probe.set_defaults(func=cmd_probe)

    backup = sub.add_parser("backup", help="save package lists, settings, roles and getprop")
    backup.set_defaults(func=cmd_backup)

    listing = sub.add_parser("list", help="list packages and their state")
    listing.add_argument("--state", choices=["all", "enabled", "disabled", "system", "user"], default="all")
    listing.set_defaults(func=cmd_list)

    roles = sub.add_parser("roles", help="show dialer/SMS/Home/IME role holders")
    roles.set_defaults(func=cmd_roles)

    plan = sub.add_parser("plan", help="show a profile's plan for this phone")
    plan.add_argument("--profile", required=True, help="profile id or path")
    plan.add_argument("--dry-run", action="store_true", help="accepted for symmetry; plan never changes anything")
    plan.set_defaults(func=cmd_plan)

    apply_cmd = sub.add_parser("apply", help="apply a matching profile's disable list")
    apply_cmd.add_argument("--profile", required=True, help="profile id or path")
    apply_cmd.add_argument("--yes", action="store_true", help="actually change the phone")
    apply_cmd.add_argument("--batch-size", type=int, default=5, help="packages per batch (default 5)")
    apply_cmd.set_defaults(func=cmd_apply)

    wizard = sub.add_parser("wizard", help="guided backup, profile choice and per-package review")
    wizard.add_argument("--profile", help="profile id or path; skip automatic matching")
    wizard.set_defaults(func=cmd_wizard)

    disable = sub.add_parser("disable", help="disable one or more packages (checks protected list and roles)")
    disable.add_argument("packages", nargs="+")
    disable.set_defaults(func=cmd_disable)

    silence_cmd = sub.add_parser(
        "silence", help="turn off an app's notifications (Android 13+; checks protected list and roles)"
    )
    silence_cmd.add_argument("packages", nargs="+")
    silence_cmd.set_defaults(func=cmd_silence)

    unsilence_cmd = sub.add_parser("unsilence", help="turn an app's notifications back on")
    unsilence_cmd.add_argument("packages", nargs="+")
    unsilence_cmd.set_defaults(func=cmd_unsilence)

    enable = sub.add_parser("enable", help="re-enable one or more packages")
    enable.add_argument("packages", nargs="+")
    enable.set_defaults(func=cmd_enable)

    restore = sub.add_parser("restore", help="undo everything this tool silenced or disabled")
    restore.add_argument("--dry-run", action="store_true")
    restore.add_argument(
        "--from-backup",
        metavar="DIR",
        help="if the undo journal is lost, infer changes from a backup's meta.json",
    )
    restore.add_argument(
        "--yes",
        action="store_true",
        help="confirm the changes proposed by --from-backup",
    )
    restore.set_defaults(func=cmd_restore)

    verify = sub.add_parser("verify", help="check dialer, SMS, Home, keyboard, Play and protected packages")
    verify.set_defaults(func=cmd_verify)

    extra.add_subparsers(sub)
    _common().add_subparsers(sub)
    reboot.add_subparsers(sub, _seconds)
    _bisect().add_subparsers(sub)
    _upkeep().add_subparsers(sub)
    return parser


def utf8_streams() -> None:
    """Write UTF-8 when stdout/stderr are piped (an agent reads them): on Windows a pipe defaults to
    the ANSI code page, which cannot print Spanish accents or symbols. A terminal is left alone."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            if stream.isatty():
                continue
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError, AttributeError):
            pass


def main(argv: Optional[List[str]] = None) -> int:
    utf8_streams()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args) or 0
    except adb.AdbError as exc:
        ui.die(str(exc))
    except adb.StateError as exc:
        ui.die(str(exc))
    except (KeyError, ValueError) as exc:
        ui.die(str(exc))
    except OSError as exc:
        ui.die(f"file error: {exc}")
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
