"""Silence: revoke an app's notification permission (Android 13+) and its undo.

The only state changes are `pm revoke <pkg> android.permission.POST_NOTIFICATIONS` and its undo,
`pm grant <pkg> android.permission.POST_NOTIFICATIONS`. The command layer in `phone.py` runs the
phone-wide guards (writable phone, backup for this build, role holders) before calling these.
"""

from __future__ import annotations

import re
import sys
from typing import Any, Dict, List, Optional

try:  # imported as tools.silence
    from . import adb, profiles, protected, ui
except ImportError:  # run from tools/
    import adb  # type: ignore
    import profiles  # type: ignore
    import protected  # type: ignore
    import ui  # type: ignore

MIN_SDK = 33
# `pm revoke` output meaning "this app has nothing to silence": a SKIP, never a batch failure.
NOTHING_TO_SILENCE = ("has not requested permission", "not a changeable permission type", "Unknown permission")


def unsupported_message(package: str) -> str:
    return (
        "silence_unsupported: Android 12 or older has no notification permission. "
        f"Run: cleanyourphone ads open {package} --notifications"
    )


def phone_sdk(serial: str) -> int:
    try:
        return int(adb.getprop(serial, "ro.build.version.sdk") or 0)
    except ValueError:
        return 0


def _output(result: Any) -> str:
    return ((result.stdout or "") + "\n" + (result.stderr or "")).strip()


def _refused(output: str) -> bool:
    return "SecurityException" in output or bool(re.search(r"(?im)^\s*(error|exception)", output))


def _xiaomi_hint(output: str) -> str:
    if "SecurityException" in output:
        return " On Xiaomi, turn on Developer options > USB debugging (Security settings), then retry."
    return ""


def silence_one(
    serial: str,
    package: str,
    meta: Dict[str, Any],
    applied: Dict[str, Any],
    why: str = "manual",
    holders: Optional[Dict[str, List[str]]] = None,
    ime: Optional[str] = None,
    done: Optional[List[str]] = None,
) -> bool:
    """Revoke POST_NOTIFICATIONS for one package after the guards; journal it before the read-back.

    Returns False (SKIP, nothing journaled) when the app is already silenced or never requested
    the permission. `holders` and `ime` must come from `phone.guard_roles`; without them this fails
    closed. A package already in the silence journal may be silenced again (its entry is the
    baseline: it was granted before this tool first revoked it).
    """
    if not adb.valid_package(package):
        ui.die(f"invalid package name: {package!r}")
    if phone_sdk(serial) < MIN_SDK:
        ui.die(unsupported_message(package))
    protected_reason = protected.reason(package)
    if protected_reason:
        ui.die(f"refusing {package}: protected ({protected_reason})")
    if holders is None or ime is None:
        ui.die(f"refusing {package}: the current role holders were not read. Nothing changed.")
    block = profiles.role_conflict(package, holders, ime)
    if block:
        ui.die(f"refusing {package}: {block}. Its notifications stay on.")

    installed_then = set(meta.get("enabled", [])) | set(meta.get("disabled", []))
    if package not in installed_then:
        ui.die(f"refusing {package}: it was not installed in the backup. Run `cleanyourphone backup` again.")
    recorded = meta.get("notifications")
    if not isinstance(recorded, dict) or not recorded:
        ui.die("the newest backup has no notification state. Run `cleanyourphone backup` again.")
    previous = applied.get("silenced", {}).get(package)
    from_journal = isinstance(previous, dict)
    if not from_journal:
        if package not in recorded:
            print(f"SKIP {package}: nothing to silence")
            return False
        if recorded[package] is not True:
            print(f"SKIP {package}: already silenced")
            return False

    current = adb.notification_grants(serial)
    if package not in current:
        print(f"SKIP {package}: nothing to silence")
        return False
    if current[package] is not True:
        print(f"SKIP {package}: already silenced")
        return False

    result = adb.adb_run(["shell", f"pm revoke {package} {adb.POST_NOTIFICATIONS}"], serial=serial)
    output = _output(result)
    if any(marker in output for marker in NOTHING_TO_SILENCE):
        print(f"SKIP {package}: nothing to silence")
        return False
    if _refused(output) or result.returncode != 0:
        ui.die(f"pm revoke refused {package}: {output or 'no output'}.{_xiaomi_hint(output)}")

    # Record before the read-back: if the next query fails, restore must still grant it back.
    applied.setdefault("silenced", {})[package] = {
        "at": adb.now(),
        "why": why,
        "backup": str(previous.get("backup", "")) if from_journal else str(meta.get("timestamp", "")),
    }
    adb.save_applied(serial, applied)
    if done is not None:
        done.append(package)
    print(f"SILENCED {package}")
    return True


def grant(serial: str, package: str) -> None:
    """`pm grant` POST_NOTIFICATIONS; dies when the phone refuses."""
    if not adb.valid_package(package):
        ui.die(f"invalid package name: {package!r}")
    result = adb.adb_run(["shell", f"pm grant {package} {adb.POST_NOTIFICATIONS}"], serial=serial)
    output = _output(result)
    if _refused(output) or result.returncode != 0:
        ui.die(f"pm grant refused {package}: {output or 'no output'}.{_xiaomi_hint(output)}")


def unsilence_one(serial: str, package: str, applied: Dict[str, Any], record: bool = True) -> bool:
    """Grant POST_NOTIFICATIONS back and read it back; drop the journal entry when `record`."""
    grant(serial, package)
    if adb.notification_grants(serial).get(package) is not True:
        ui.die(f"pm grant did not turn notifications back on for {package}.")
    if record:
        applied.setdefault("silenced", {}).pop(package, None)
        adb.save_applied(serial, applied)
    print(f"UNSILENCED {package}")
    return True


def rollback_silence(serial: str, packages: List[str], applied: Dict[str, Any]) -> None:
    """Best-effort re-grant of the packages a failed batch silenced."""
    for package in packages:
        try:
            unsilence_one(serial, package, applied)
        except BaseException as exc:  # keep trying the rest, then report
            print(f"ROLLBACK FAILED {package}: {exc}", file=sys.stderr)


def still_silenced(serial: str, packages: List[str]) -> List[str]:
    """Packages from `packages` whose permission is still revoked (installed and `false`)."""
    current = adb.notification_grants(serial)
    return sorted(package for package in packages if current.get(package) is False)


def still_granted(serial: str, packages: List[str]) -> List[str]:
    current = adb.notification_grants(serial)
    return sorted(package for package in packages if current.get(package) is not False)
