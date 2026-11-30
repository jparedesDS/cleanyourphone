"""Post-change health checks for CleanYourPhone."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

try:  # imported as tools.checks
    from . import adb, protected, ui
except ImportError:  # run from tools/
    import adb  # type: ignore
    import protected  # type: ignore
    import ui  # type: ignore


def verify_checks(
    serial: str, read_only: bool = False, search_undone: Optional[Set[str]] = None
) -> List[Dict[str, str]]:
    """Health checks. `read_only` (the `verify` and `report` commands): a role that the legacy
    reads (no `cmd role`) cannot read is a WARN, not a FAIL. After a change (batches, bisect,
    restart) it stays a FAIL, so a role that became unreadable rolls the batch back.
    `search_undone`: disabled apps a `bisect` search turned back on for a test; they are not
    reported as re-enabled.
    """
    checks: List[Dict[str, str]] = []

    def add(check: str, status: str, detail: str) -> None:
        checks.append({"check": check, "status": status, "detail": detail})

    probe = adb.probe_device(serial)
    add("Device", "PASS", f"{probe['brand']} {probe['model']} ({probe['device']}), Android {probe['android']}")
    sdk = int(probe["sdk"] or 0)
    if sdk >= ui.TESTED_SDK:
        add("Android", "PASS", f"SDK {sdk}")
    elif sdk >= ui.MIN_WRITE_SDK:
        add("Android", "WARN", f"SDK {sdk}: {ui.ANDROID_6_7_LABEL}")
    elif sdk > 0:
        add("Android", "FAIL", f"SDK {sdk}: read-only; CleanYourPhone cannot turn apps off on Android 5 or older")
    else:
        add("Android", "FAIL", "SDK unknown: read-only until the Android version can be read")

    if probe["is_tv"]:
        add("Device type", "FAIL", "This is an Android TV/box; use cleanyour.tv, not this skill")
    else:
        add("Device type", "PASS", "Phone/tablet")

    if probe["managed"] is None:
        add("Managed device", "WARN", "Cannot read dumpsys device_policy; do not change packages")
    elif probe["managed"]:
        add("Managed device", "WARN", "Device owner or profile owner detected; do not change packages")
    else:
        add("Managed device", "PASS", "No device/profile owner")

    users = probe.get("users")
    if users is None:
        add("Android users", "WARN", "Cannot read pm list users")
    elif users > 1:
        add("Android users", "WARN", f"{users} users (work profile, guest or clone); do not change packages")
    else:
        add("Android users", "PASS", "1 user")

    enabled = adb.package_set(serial, "-e")
    legacy = False  # roles read without `cmd role`: an empty role means "cannot read", not "none"
    try:
        holders, supported = adb.role_holders(serial, sdk=sdk)
        legacy = not supported
    except adb.AdbError as exc:
        add("Role holders", "FAIL", f"cannot read: {exc}")
        holders, supported = {}, False

    def role_check(label: str, role: str) -> None:
        values = holders.get(role, [])
        live = [package for package in values if package in enabled]
        if live:
            add(label, "PASS", ", ".join(live))
        elif legacy and not values:
            add(label, "WARN" if read_only else "FAIL", f"cannot read on Android {probe['android'] or '?'}")
        else:
            add(label, "FAIL", f"no enabled {label.lower()} app")

    telephony = probe["telephony"]
    if telephony:
        role_check("Dialer", "DIALER")
        role_check("SMS", "SMS")
    else:
        add("Telephony", "WARN", "No telephony package (tablet or Wi-Fi-only device)")
    role_check("Home", "HOME")
    try:
        ime = adb.read_default_ime(serial)
        ime_status = "PASS" if ime and ime in enabled else "FAIL"
        ime_detail = ime or "no default IME"
        if ime and ime not in enabled:
            ime_detail += " (disabled)"
        add("Keyboard", ime_status, ime_detail)
    except adb.AdbError as exc:
        add("Keyboard", "FAIL", f"cannot read default_input_method: {exc}")
    if supported and not holders.get("EMERGENCY"):
        add("Emergency role", "WARN", "No emergency role holder reported")
    for package, label in (
        ("com.google.android.gms", "Play Services"),
        ("com.android.vending", "Play Store"),
    ):
        if adb.package_installed(serial, package):
            add(label, "PASS" if package in enabled else "FAIL", package)
        else:
            add(label, "WARN", f"{package} not installed")

    disabled = adb.package_set(serial, "-d")
    unidentified = ""
    try:
        applied = adb.load_applied(serial).get("packages", {})
        _, meta = adb.latest_backup(serial)
    except adb.UnknownDeviceError as exc:
        # Verify is read-only: report the missing journal instead of aborting the health check.
        unidentified = str(exc)
        applied, meta = {}, None
    meta_fingerprint = str(((meta or {}).get("probe") or {}).get("fingerprint", "")).strip()
    if meta and meta_fingerprint and meta_fingerprint == probe["fingerprint"]:
        before = set(meta.get("enabled", []))
        bad = sorted(package for package in disabled if package in before and protected.is_protected(package))
        if bad:
            add("Protected packages", "FAIL", "disabled: " + ", ".join(bad[:8]))
        else:
            add("Protected packages", "PASS", "none disabled")
    else:
        bad = sorted(package for package in disabled if package in applied and protected.is_protected(package))
        if bad:
            add("Protected packages", "FAIL", "disabled by this tool: " + ", ".join(bad[:8]))
        elif any(protected.is_protected(package) for package in disabled):
            add("Protected packages", "WARN", "protected packages were already disabled outside this tool")
        else:
            add("Protected packages", "PASS", "none disabled")

    on_for_test = {package for package in applied if package not in disabled and package in (search_undone or set())}
    reenabled = sorted(package for package in applied if package not in disabled and package not in on_for_test)
    if unidentified:
        add("Recorded changes", "WARN", f"journal and backup not read: {unidentified}")
    elif reenabled:
        add("Recorded changes", "WARN", "re-enabled since the change (OTA?): " + ", ".join(reenabled[:8]))
    elif applied:
        detail = f"{len(applied) - len(on_for_test)} package(s) still disabled"
        if on_for_test:
            detail += f"; {len(on_for_test)} on for a test of the search in progress"
        add("Recorded changes", "PASS", detail)
    else:
        add("Recorded changes", "PASS", "no packages disabled by this tool")

    level = probe["battery"].get("level")
    if level is not None:
        add("Battery", "WARN" if level < 15 else "PASS", f"{level}%")

    for label, command, bad_value in (
        ("Airplane mode", "settings get global airplane_mode_on", "1"),
        ("Wi-Fi", "settings get global wifi_on", "0"),
        ("Mobile data", "settings get global mobile_data", "0"),
    ):
        value = adb.shell(command, serial=serial).strip()
        if value == bad_value:
            add(label, "WARN", f"{value} (off)")
        else:
            add(label, "PASS", value or "unknown")

    boot = adb.getprop(serial, "sys.boot_completed")
    add("Boot completed", "PASS" if boot == "1" else "WARN", boot or "not reported")

    return checks


def print_checks(checks: List[Dict[str, str]]) -> None:
    ui.print_table(["CHECK", "STATUS", "DETAIL"], [[c["check"], c["status"], c["detail"]] for c in checks])


def has_failures(checks: List[Dict[str, str]]) -> bool:
    return any(check["status"] == "FAIL" for check in checks)
