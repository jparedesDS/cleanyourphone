"""ADB wrapper and parsers for CleanYourPhone. Stdlib only, no phone-side install."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple


def _source_root() -> Optional[Path]:
    """Return the repository root in a source checkout, or None in an installed package."""
    candidate = Path(__file__).resolve().parent.parent
    return candidate if (candidate / "profiles").is_dir() else None


_SOURCE_ROOT = _source_root()
ROOT = _SOURCE_ROOT or Path.home() / ".cleanyourphone"
BACKUP_DIR = Path(os.environ.get("CLEANYOURPHONE_BACKUP", ROOT / "backup"))
STATE_DIR = Path(os.environ.get("CLEANYOURPHONE_STATE", Path.home() / ".cleanyourphone"))

ROLES = {
    "DIALER": "android.app.role.DIALER",
    "SMS": "android.app.role.SMS",
    "HOME": "android.app.role.HOME",
    "ASSISTANT": "android.app.role.ASSISTANT",
    "EMERGENCY": "android.app.role.EMERGENCY",
}

# The first SDK whose `cmd role` has `get-role-holders` (Android 14).
ROLE_HOLDERS_SDK = 34

PROPS = [
    "ro.product.brand",
    "ro.product.manufacturer",
    "ro.product.model",
    "ro.product.device",
    "ro.product.name",
    "ro.build.version.release",
    "ro.build.version.sdk",
    "ro.build.version.security_patch",
    "ro.build.fingerprint",
    "ro.build.display.id",
    "ro.build.characteristics",
    "ro.boot.verifiedbootstate",
    "ro.boot.flash.locked",
    "ro.debuggable",
]


class AdbError(RuntimeError):
    """A problem before or while talking to the phone."""


class UnknownDeviceError(AdbError):
    """The phone cannot be identified over this connection (Wi-Fi and no usable serial number)."""


class StateError(RuntimeError):
    """A local state file is corrupt or unreadable. Never guess: stop and keep the evidence."""


PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)*$")
SENSITIVE_PROP_KEYS = ("serialno", "imei", "meid", "macaddr", "android_id")


def valid_package(package: str) -> bool:
    """True for a plausible Android package name.

    Package names are interpolated into `adb shell` commands, so this is a small security
    boundary as well as a typo check. It refuses spaces, semicolons, slashes and shell syntax.
    """
    return bool(PACKAGE_RE.match(package))


def redact_getprop(text: str) -> str:
    """Remove serial numbers, IMEIs and MAC addresses from a getprop dump.

    The backup is local and git-ignored, but it does not need these values to undo a debloat.
    """
    lines: List[str] = []
    for line in text.splitlines():
        match = re.match(r"^(\[[^\]]+\]):\s*\[.*\]\s*$", line)
        if match and any(key in match.group(1).lower() for key in SENSITIVE_PROP_KEYS):
            lines.append(f"{match.group(1)}: [redacted]")
        else:
            lines.append(line)
    return "\n".join(lines)


def find_adb() -> Optional[str]:
    """Find adb on PATH, in the usual SDK locations, or via the ADB environment variable."""
    env = os.environ.get("ADB")
    if env and Path(env).is_file():
        return env
    found = shutil.which("adb")
    if found:
        return found
    home = Path.home()
    local = os.environ.get("LOCALAPPDATA")
    candidates: List[Path] = []
    if local:
        winget = Path(local) / "Microsoft" / "WinGet"
        candidates += [
            Path(local) / "Android/Sdk/platform-tools/adb.exe",
            winget / "Links" / "adb.exe",
            *sorted(winget.glob("Packages/Google.PlatformTools*/platform-tools/adb.exe"))[:1],
        ]
    candidates += [
        home / "AppData/Local/Android/Sdk/platform-tools/adb.exe",
        home / "Library/Android/sdk/platform-tools/adb",
        home / "Android/Sdk/platform-tools/adb",
        Path("/usr/bin/adb"),
        Path("/usr/local/bin/adb"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


ADB = find_adb()


def adb_run(args: List[str], serial: Optional[str] = None, timeout: int = 120) -> subprocess.CompletedProcess:
    """Run one adb command and return the completed process."""
    if not ADB:
        raise AdbError(
            "adb not found. Install Android SDK Platform-Tools and add it to PATH, or set ADB to the "
            "full path of the adb executable."
        )
    command = [ADB]
    if serial:
        command += ["-s", serial]
    command += list(args)
    try:
        return subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise AdbError(f"adb not found at {ADB}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise AdbError(f"adb timed out after {timeout}s: {' '.join(command)}") from exc


def shell(command: str, serial: Optional[str] = None, timeout: int = 120) -> str:
    """Run one shell command on the phone and return stdout, stripped."""
    result = adb_run(["shell", command], serial=serial, timeout=timeout)
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "").strip()
        raise AdbError(f"adb shell failed ({result.returncode}): {message or command}")
    return result.stdout.strip()


def devices(timeout: int = 120) -> List[Dict[str, str]]:
    """Parse `adb devices -l`."""
    result = adb_run(["devices", "-l"], timeout=timeout)
    if result.returncode != 0:
        raise AdbError((result.stderr or result.stdout or "adb devices failed").strip())
    found: List[Dict[str, str]] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            found.append({"serial": parts[0], "state": parts[1], "details": " ".join(parts[2:])})
    return found


def pick_serial(explicit: Optional[str] = None) -> str:
    """Pick the one connected phone, or fail with instructions."""
    serial = explicit or os.environ.get("ANDROID_SERIAL")
    found = devices()
    if serial:
        match = next((item for item in found if item["serial"] == serial), None)
        if not match:
            raise AdbError(f"device {serial} is not connected. Connected: {format_devices(found)}")
        if match["state"] != "device":
            raise AdbError(f"device {serial} is {match['state']}. Unlock the phone and accept the USB debugging prompt.")
        return serial
    if not found:
        raise AdbError(
            "no Android device found. Connect the phone by USB, enable Developer options > USB debugging, "
            "and accept the 'Allow USB debugging?' prompt."
        )
    if len(found) > 1:
        raise AdbError(f"more than one device. Pass --serial <serial>. Connected: {format_devices(found)}")
    only = found[0]
    if only["state"] != "device":
        raise AdbError(f"device {only['serial']} is {only['state']}. Unlock the phone and accept the USB debugging prompt.")
    return only["serial"]


def format_devices(found: List[Dict[str, str]]) -> str:
    if not found:
        return "(none)"
    return ", ".join(f"{item['serial']} ({item['state']})" for item in found)


def getprop(serial: str, key: str) -> str:
    return shell(f"getprop {key}", serial=serial).strip()


def owner_unlocked(serial: str, sdk: Any) -> Optional[bool]:
    """Is the owner's storage open (`sys.user.0.ce_available`)? None below Android 9 or when adb cannot read it;
    an empty answer means locked.

    It is "true" from the first unlock after a restart. Never raises: a probe must not fail on it.
    """
    try:
        if int(sdk) < 28:
            return None
        value = getprop(serial, "sys.user.0.ce_available")
    except (AdbError, TypeError, ValueError):
        return None
    return value == "true"  # empty before the first unlock


def parse_battery(text: str) -> Dict[str, Any]:
    def number(key: str) -> Optional[int]:
        match = re.search(rf"(?m)^\s*{re.escape(key)}:\s*(-?\d+)", text)
        return int(match.group(1)) if match else None

    return {
        "level": number("level"),
        "status": number("status"),
        "health": number("health"),
        "temperature": number("temperature"),
        "voltage": number("voltage"),
    }


def _owner_lines(text: str) -> List[str]:
    """Collect lines inside `Device Owner(s):` / `Profile Owner(s):` dumpsys sections."""
    lines = text.splitlines()
    selected: List[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        low = stripped.lower()
        heading = (
            low.startswith("device owner:")
            or low.startswith("profile owner:")
            or low.startswith("device owners:")
            or low.startswith("profile owners:")
            or low.startswith("profile owner (user ")  # Android 6-9: `Profile Owner (User 0): `
            or low.startswith("mdeviceowner=")
            or low.startswith("deviceowner=")
            or low.startswith("mprofileowner=")
            or low.startswith("profileowner=")
        )
        if not heading:
            index += 1
            continue

        selected.append(line)
        inline = "admin=" in low or "component=" in low or "componentinfo{" in low
        base = len(line) - len(line.lstrip())
        index += 1
        if inline:
            continue
        while index < len(lines):
            child = lines[index]
            child_stripped = child.strip()
            if not child_stripped:
                index += 1
                continue
            indent = len(child) - len(child.lstrip())
            if indent <= base and child_stripped.endswith(":"):
                break
            selected.append(child)
            index += 1
    return selected


def is_managed(serial: str) -> Optional[bool]:
    """True/False when device policy can be read; None when it cannot be determined.

    Fail closed: the caller must stop on None. A heading such as "Device Owner Type: -1" is not
    an owner; only a real ComponentInfo/admin line inside an owner section counts.
    """
    try:
        text = shell("dumpsys device_policy", serial=serial)
    except AdbError:
        return None
    if not text.strip():
        return None
    low_text = text.lower()
    if any(
        marker in low_text
        for marker in ("permission denial", "can't find service", "service not found", "unknown command", "error:")
    ):
        return None
    for line in _owner_lines(text):
        low = line.lower()
        if "null" in low or "none" in low:
            continue
        match = re.search(r"ComponentInfo\{([A-Za-z][A-Za-z0-9_.]+)/", line, re.I)
        if not match:
            match = re.search(r"(?:admin|component)\s*=\s*([A-Za-z][A-Za-z0-9_.]+)/", line, re.I)
        if match and match.group(1).lower() not in ("null", "none"):
            return True
    return False


def user_count(serial: str) -> Optional[int]:
    """Number of Android users, including work profiles and guests; None if unreadable."""
    out = _shell_or_empty("pm list users", serial)
    if not out.strip() or _pm_error(out):
        return None
    count = len(re.findall(r"UserInfo\{", out))
    return count if count >= 1 else None


def probe_device(serial: str) -> Dict[str, Any]:
    props = {key: getprop(serial, key) for key in PROPS}
    battery = parse_battery(shell("dumpsys battery", serial=serial))
    characteristics = props.get("ro.build.characteristics", "") or ""
    sdk = 0
    try:
        sdk = int(props.get("ro.build.version.sdk") or 0)
    except ValueError:
        sdk = 0
    return {
        "serial": serial,
        "brand": props.get("ro.product.brand", ""),
        "manufacturer": props.get("ro.product.manufacturer", ""),
        "model": props.get("ro.product.model", ""),
        "device": props.get("ro.product.device", ""),
        "product": props.get("ro.product.name", ""),
        "android": props.get("ro.build.version.release", ""),
        "sdk": sdk,
        "security_patch": props.get("ro.build.version.security_patch", ""),
        "fingerprint": props.get("ro.build.fingerprint", ""),
        "build": props.get("ro.build.display.id", ""),
        "characteristics": characteristics,
        "is_tv": "tv" in characteristics.lower() or "box" in characteristics.lower(),
        "managed": is_managed(serial),
        "users": user_count(serial),
        "telephony": package_installed(serial, "com.android.phone"),
        "battery": battery,
        "flash_locked": props.get("ro.boot.flash.locked", ""),
        "verified_boot": props.get("ro.boot.verifiedbootstate", ""),
        "debuggable": props.get("ro.debuggable", ""),
    }


POST_NOTIFICATIONS = "android.permission.POST_NOTIFICATIONS"
_DUMPSYS_PACKAGE_RE = re.compile(r"^Package \[([^\]]+)\]")
_DUMPSYS_USER_RE = re.compile(r"^User (\d+):")
_GRANT_RE = re.compile(rf"^{re.escape(POST_NOTIFICATIONS)}:\s*granted=(true|false)\b")


def parse_notification_grants(dumpsys_text: str) -> Dict[str, bool]:
    """Per package, whether POST_NOTIFICATIONS is granted to user 0, from `dumpsys package`.

    Reads only the top-level `Packages:` section (not hidden system packages or shared users) and
    only `runtime permissions:` lists; install-time permission lists are ignored. Packages without
    the permission line are absent.
    """
    grants: Dict[str, bool] = {}
    in_packages = False
    package: Optional[str] = None
    user: Optional[int] = None
    runtime_indent: Optional[int] = None
    for raw in dumpsys_text.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        indent = len(raw) - len(raw.lstrip())
        if indent == 0:
            in_packages = stripped == "Packages:"
            package, user, runtime_indent = None, None, None
            continue
        if not in_packages:
            continue
        if runtime_indent is not None and indent <= runtime_indent:
            runtime_indent = None
        match = _DUMPSYS_PACKAGE_RE.match(stripped)
        if match:
            package = match.group(1) if valid_package(match.group(1)) else None
            user, runtime_indent = None, None
            continue
        if package is None:
            continue
        match = _DUMPSYS_USER_RE.match(stripped)
        if match:
            user = int(match.group(1))
            continue
        if stripped.endswith("permissions:"):
            runtime_indent = indent if stripped == "runtime permissions:" else None
            continue
        if runtime_indent is None or user not in (None, 0):
            continue
        match = _GRANT_RE.match(stripped)
        if match and package not in grants:
            grants[package] = match.group(1) == "true"
    return grants


def notification_grants(serial: str, sdk: Optional[int] = None) -> Dict[str, bool]:
    """POST_NOTIFICATIONS state per package; `{}` below Android 13 (SDK 33). Raises AdbError."""
    if sdk is None:
        try:
            sdk = int(getprop(serial, "ro.build.version.sdk") or 0)
        except ValueError:
            sdk = 0
    if sdk < 33:
        return {}
    return parse_notification_grants(shell("dumpsys package", serial=serial))


def notification_grant(serial: str, package: str) -> Optional[bool]:
    """POST_NOTIFICATIONS for one package from `dumpsys package <pkg>`; None when not listed.

    Callers check the SDK first (Android 13+). Raises AdbError.
    """
    if not valid_package(package):
        raise ValueError(f"invalid package name: {package!r}")
    return parse_notification_grants(shell(f"dumpsys package {package}", serial=serial)).get(package)


def _shell_or_empty(command: str, serial: str) -> str:
    """Run a read-only shell command, returning '' instead of aborting a backup or probe."""
    try:
        return shell(command, serial=serial)
    except AdbError:
        return ""


def _cmd_role_missing(text: str) -> bool:
    """True when the output says the `cmd role` interface does not exist on this build."""
    low = text.lower()
    return _role_subcommand_missing(text) or any(
        marker in low
        for marker in (
            "unknown role",
            "cmd: not found",
            "cmd not found",
            "does not exist",
            # Android 7-9: `cmd` exists but has no role service (frameworks/native cmds/cmd/cmd.cpp).
            "can't find service: role",
        )
    )


def _role_subcommand_missing(text: str) -> bool:
    """True when the role service answered but has no `get-role-holders` (Android 10-13)."""
    return "unknown command" in text.lower()


def resolve_activity_package(
    serial: str,
    action: str,
    category: str = "android.intent.category.DEFAULT",
    data: str = "",
) -> Optional[str]:
    """Resolve the default package for an intent, using `cmd package resolve-activity`."""
    command = f"cmd package resolve-activity --brief -a {action} -c {category}"
    if data:
        command += f" -d {data}"
    out = _shell_or_empty(command, serial)
    for line in reversed(out.splitlines()):
        line = line.strip()
        if "/" not in line or line.startswith("priority="):
            continue
        package = line.split("/")[0].strip()
        if valid_package(package):
            return package
    return None


_DUMP_FIELD_RE = re.compile(r"^([a-z_]+)=(.*)$")


def _parse_dual_dump(text: str) -> Optional[Dict[str, List[Any]]]:
    """The tree of a text `DualDumpOutputStream` dump, or None when its shape is not exact.

    frameworks/base `core/java/com/android/internal/util/dump/DualDumpOutputStream.java`: an
    object is `name={` … `}` (`{` … `}` inside an array), a field `name=value`, and a name written
    more than once `name=[`, its items unnamed, then `]`. Each object maps a name to its values.
    """
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    if "{" not in lines:
        return None
    root: Dict[str, List[Any]] = {}
    # Open containers: an object (dict) or an array (list) with the name its items belong to.
    stack: List[Tuple[Any, str]] = []
    done = False
    for line in lines[lines.index("{"):]:
        if done:
            return None  # nothing may follow the root object
        top = stack[-1][0] if stack else None
        if line == "{":
            if not stack:
                stack.append((root, ""))
            elif isinstance(top, list):
                child: Dict[str, List[Any]] = {}
                top.append(child)
                stack.append((child, ""))
            else:
                return None
        elif line == "}":
            if not isinstance(top, dict):
                return None
            stack.pop()
            done = not stack
        elif line == "]":
            if not isinstance(top, list):
                return None
            items, name = stack.pop()
            stack[-1][0].setdefault(name, []).extend(items)
        elif isinstance(top, list):
            if "=" in line:
                return None
            top.append(line)
        elif isinstance(top, dict):
            match = _DUMP_FIELD_RE.match(line)
            if not match:
                return None
            name, value = match.groups()
            if value == "{":
                child = {}
                top.setdefault(name, []).append(child)
                stack.append((child, name))
            elif value == "[":
                stack.append(([], name))
            else:
                top.setdefault(name, []).append(value)
        else:
            return None
    return root if done else None


def parse_dumpsys_role(text: str) -> Optional[Dict[str, List[str]]]:
    """Role name -> holders for user 0 from `dumpsys role` (Android 10-13), or None if unsure.

    `RoleUserState.dump` writes `user_id`, then `roles` with a `name` and one `holders` per holder
    (none when the role has no holder) for each user (frameworks/base `services/core/java/com/
    android/server/role/` at android-11.0.0_r1; packages/modules/Permission `service/java/com/
    android/role/` at android-13.0.0_r1). Exactly one user 0 with a `roles` list is required,
    every role needs exactly one name, and every holder must be a package name; a holder line with
    commas is split. Anything else gives None, and the caller falls back to the legacy reads.
    """
    tree = _parse_dual_dump(text)
    if tree is None:
        return None
    users = [state for state in tree.get("user_states", []) if isinstance(state, dict)]
    user0 = [state for state in users if state.get("user_id") == ["0"]]
    if len(user0) != 1 or len(users) != len(tree.get("user_states", [])):
        return None
    roles = user0[0].get("roles")
    if not roles or not all(isinstance(role, dict) for role in roles):
        return None
    found: Dict[str, List[str]] = {}
    for role in roles:
        names = role.get("name", [])
        if len(names) != 1 or not isinstance(names[0], str) or names[0] in found:
            return None
        packages: List[str] = []
        for value in role.get("holders", []):
            if not isinstance(value, str):
                return None
            for package in value.split(","):
                package = package.strip()
                if not valid_package(package):
                    return None
                packages.append(package)
        found[names[0]] = sorted(set(packages))
    return found


# Where the last `role_holders` call read the holders: "cmd role", "dumpsys role" or "legacy reads".
# Only for labels shown to the person; the answer itself is the return value.
last_role_source = "cmd role"


def role_holders(serial: str, sdk: Optional[int] = None) -> Tuple[Dict[str, List[str]], bool]:
    """Return role -> package list and whether `cmd role` worked (Android 10+).

    A read failure raises AdbError. Only a genuinely missing `cmd role` interface falls back: with
    no `get-role-holders` (Android 10-13) to the role service's own `dumpsys role`, and when that
    cannot be parsed or there is no role service (before Android 10) to the legacy reads. Both
    leave out every role they cannot read for certain. The caller must check `missing_roles` and
    that every holder is enabled before changing a package. `sdk` (from the probe) picks the
    legacy reads; it is read from the phone when not given.
    """
    global last_role_source
    last_role_source = "cmd role"
    holders: Dict[str, List[str]] = {}
    supported = True
    subcommand_missing = False
    for name, role in ROLES.items():
        result = adb_run(["shell", f"cmd role get-role-holders {role}"], serial=serial)
        out = (result.stdout or "").strip()
        err = (result.stderr or "").strip()
        combined = f"{out}\n{err}".strip()
        low = combined.lower()
        if _cmd_role_missing(combined):
            if not sdk:
                try:
                    sdk = int(getprop(serial, "ro.build.version.sdk") or 0)
                except ValueError:
                    sdk = 0
            # The role service exists from Android 10 (SDK 29). There, or on an unknown version, a
            # missing one is a failure to read (e.g. system_server still starting), never "older".
            # `get-role-holders` arrived in Android 14 (SDK 34; packages/modules/Permission
            # RoleShellCommand.java: absent at android-13.0.0_r83, present at android-14.0.0_r1).
            # On 10-13 the service answers "Unknown command: get-role-holders" and only the legacy
            # reads can stand in. From 14 on that answer is a failed read.
            subcommand_missing = _role_subcommand_missing(combined)
            newest = ROLE_HOLDERS_SDK if subcommand_missing else 29
            if not 0 < sdk < newest:
                raise AdbError(f"cannot read role {name}: the role service is unavailable ({combined})")
            supported = False
            break
        if result.returncode != 0:
            raise AdbError(f"cannot read role {name}: {combined or 'no output'}")
        if any(
            marker in low
            for marker in ("error:", "exception", "permission denial", "not allowed", "can't find service", "service not found")
        ):
            raise AdbError(f"cannot read role {name}: {combined}")
        packages: List[str] = []
        # Android 12+ (packages/modules/Permission RoleShellCommand) prints every holder on one
        # line joined by ";", or an empty line when the role has none.
        for line in out.replace(";", "\n").splitlines():
            line = line.strip()
            if not line or line.lower().startswith("error"):
                continue
            package = line.split("/")[0].strip()
            if package and not package.startswith("priority=") and valid_package(package):
                packages.append(package)
        holders[name] = sorted(set(packages))

    if not supported:
        holders = {}
        # Android 10-13: the role service is there, only its shell command is older. Its dump is
        # the role state itself; the legacy reads below can miss a holder (e.g. SMS after a reboot).
        dumped = None
        if subcommand_missing and sdk >= 29:
            dumped = parse_dumpsys_role(_shell_or_empty("dumpsys role", serial))
        if dumped is not None:
            last_role_source = "dumpsys role"
            return {name: dumped[role] for name, role in ROLES.items() if role in dumped}, supported
        for name, package in (
            ("DIALER", legacy_dialer_package(serial, sdk)),
            ("SMS", legacy_sms_package(serial, sdk)),
            ("HOME", default_home_package(serial, sdk)),
        ):
            if package:
                holders[name] = [package]
        last_role_source = "legacy reads"
    return holders, supported


def missing_roles(holders: Dict[str, List[str]], telephony: bool) -> List[str]:
    """Critical roles with no known holder: DIALER and SMS on a phone with telephony, and HOME."""
    wanted = (["DIALER", "SMS"] if telephony else []) + ["HOME"]
    return [role for role in wanted if not holders.get(role)]


_COMPONENT_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_.]*)/([A-Za-z0-9_.$]+)$")


def _brief_components(text: str) -> List[str]:
    """The `pkg/.Class` lines of `cmd package resolve-activity|query-activities --brief`."""
    found = []
    for line in text.splitlines():
        match = _COMPONENT_RE.match(line.strip())
        if match and valid_package(match.group(1)):
            found.append(match.group(0))
    return found


def default_activity_package(
    serial: str,
    action: str,
    category: str = "android.intent.category.DEFAULT",
    data: str = "",
) -> Optional[str]:
    """The package that opens this intent without asking, or None. Needs `cmd` (Android 7+).

    With no default, `resolve-activity` answers the chooser (`android/...ResolverActivity`, or an
    OEM's custom resolver). The answer counts only if `query-activities` lists that same activity
    for the same intent; otherwise the holder is unknown.
    """
    intent = f"-a {action} -c {category}" + (f" -d {data}" if data else "")
    resolved = _brief_components(_shell_or_empty(f"cmd package resolve-activity --brief {intent}", serial))
    if len(resolved) != 1:
        return None
    listed = _brief_components(_shell_or_empty(f"cmd package query-activities --brief {intent}", serial))
    if resolved[0] not in listed:
        return None
    return resolved[0].split("/")[0]


def _single_package(text: str) -> Optional[str]:
    """One package name alone in the output (`settings get`, `telecom get-default-dialer`), else None."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 1:
        return None
    value = lines[0]
    return value if value != "null" and valid_package(value) else None


def legacy_dialer_package(serial: str, sdk: int) -> Optional[str]:
    """The default dialer without `cmd role`, or None when it cannot be read for certain.

    `telecom get-default-dialer` (Android 6+) prints TelecomManager's answer: the person's
    choice, else the system dialer, else `null` (none: unknown). Only when that command is missing
    or fails do the secure setting and, on Android 7+, intent resolution stand in.
    """
    out = _shell_or_empty("telecom get-default-dialer", serial)
    if [line.strip() for line in out.splitlines() if line.strip()] == ["null"]:
        return None
    package = _single_package(out)
    if package:
        return package
    package = _single_package(_shell_or_empty("settings get secure dialer_default_application", serial))
    if package:
        return package
    if sdk >= 24:
        return default_activity_package(serial, "android.intent.action.DIAL")
    return None


def legacy_sms_package(serial: str, sdk: int) -> Optional[str]:
    """The default SMS app without `cmd role`: the secure setting, then (Android 7+) the intent."""
    package = _single_package(_shell_or_empty("settings get secure sms_default_application", serial))
    if package:
        return package
    if sdk >= 24:
        return default_activity_package(serial, "android.intent.action.SENDTO", data="sms:")
    return None


_PREFERRED_ENTRY_RE = re.compile(r"^\s*[0-9a-f]+ ([A-Za-z][A-Za-z0-9_.]*)/[A-Za-z0-9_.$]+\s*$")
_FILTER_DATA = ("Scheme:", "Type:", "Authority:", "Path:", "SchemePrefix:", "SchemeSsp:", "SchemeSspPrefix:")


def parse_preferred_home(text: str) -> Optional[str]:
    """The Home app chosen with "Always", from `dumpsys package preferred` (Android 6), or None.

    Reads only `Preferred Activities User 0:`. An entry counts when its filter is MAIN + HOME with
    no data and `mAlways=true`: PackageManagerService then resolves Home to it. No such entry, or
    entries for more than one package, means the Home app is unknown. A phone whose owner never
    chose a Home app (one launcher) has no entry, so its Home app is unknown too.
    """
    entries: List[Dict[str, Any]] = []
    entry: Optional[Dict[str, Any]] = None
    in_user0 = False
    for raw in text.splitlines():
        if raw.startswith("Preferred Activities User "):
            in_user0 = raw.strip() == "Preferred Activities User 0:"
            entry = None
            continue
        if raw.strip() and not raw[:1].isspace():
            in_user0, entry = False, None  # another dumpsys section
            continue
        if not in_user0:
            continue
        match = _PREFERRED_ENTRY_RE.match(raw)
        if match:
            entry = {"package": match.group(1), "always": False, "actions": set(), "categories": set(), "data": False}
            entries.append(entry)
            continue
        if entry is None:
            continue
        line = raw.strip()
        if line.startswith("mMatch=") and "mAlways=true" in line.split():
            entry["always"] = True
        elif line.startswith('Action: "') and line.endswith('"'):
            entry["actions"].add(line[len('Action: "'):-1])
        elif line.startswith('Category: "') and line.endswith('"'):
            entry["categories"].add(line[len('Category: "'):-1])
        elif line.startswith(_FILTER_DATA):
            entry["data"] = True
    packages = {
        item["package"]
        for item in entries
        if item["always"]
        and not item["data"]
        and "android.intent.action.MAIN" in item["actions"]
        and "android.intent.category.HOME" in item["categories"]
    }
    if len(packages) != 1:
        return None
    package = packages.pop()
    return package if valid_package(package) and package != "android" else None


def default_home_package(serial: str, sdk: int) -> Optional[str]:
    """The current Home app without `cmd role`, or None when it cannot be read for certain.

    Android 7+ resolves the HOME intent with `cmd package`. Android 6 has no `cmd`: its only read
    is the "Always" choice in `dumpsys package preferred`. Never guess from the app on screen.
    """
    if sdk >= 24:
        return default_activity_package(serial, "android.intent.action.MAIN", "android.intent.category.HOME")
    return parse_preferred_home(_shell_or_empty("dumpsys package preferred", serial))


def home_activities(serial: str) -> List[str]:
    """Every Home activity (informational: backup and `roles`). Empty without `cmd` (Android 6)."""
    out = _shell_or_empty(
        "cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME",
        serial,
    )
    return sorted(set(_brief_components(out)))


def read_default_ime(serial: str) -> str:
    """Read the current keyboard, raising AdbError if the setting cannot be read."""
    out = shell("settings get secure default_input_method", serial=serial).strip()
    if not out or out == "null":
        return ""
    return out.split("/")[0].strip()


def default_ime(serial: str) -> str:
    """Best-effort keyboard read for backups; security-sensitive callers use read_default_ime."""
    try:
        return read_default_ime(serial)
    except AdbError:
        return ""


def parse_packages(text: str) -> List[str]:
    packages: List[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("package:"):
            continue
        rest = line[len("package:") :]
        if "=" in rest:
            rest = rest.rsplit("=", 1)[1]
        package = rest.strip()
        if package:
            packages.append(package)
    return packages


def _pm_error(text: str) -> str:
    """Return an error line from `pm` output, or ''. Prevents an empty/error list being read as 'none'."""
    for line in text.splitlines():
        stripped = line.strip()
        low = stripped.lower()
        if (
            low.startswith("error")
            or "permission denial" in low
            or "can't find service" in low
            or "service not found" in low
        ):
            return stripped
    return ""


def package_set(serial: str, flag: str = "") -> set:
    command = "pm list packages" + (f" {flag}" if flag else "")
    text = shell(command, serial=serial)
    error = _pm_error(text)
    if error:
        raise AdbError(f"cannot list packages ({command}): {error}")
    return set(parse_packages(text))


def package_installed(serial: str, package: str) -> bool:
    out = shell(f"pm list packages {package}", serial=serial)
    error = _pm_error(out)
    if error:
        raise AdbError(f"cannot query package {package}: {error}")
    return f"package:{package}" in {line.strip() for line in out.splitlines()}


def package_disabled(serial: str, package: str) -> bool:
    return package in package_set(serial, "-d")


def package_enabled(serial: str, package: str) -> bool:
    return package in package_set(serial, "-e")


def dns_status(serial: str) -> Dict[str, str]:
    mode = shell("settings get global private_dns_mode", serial=serial).strip()
    specifier = shell("settings get global private_dns_specifier", serial=serial).strip()
    for value in (mode, specifier):
        low = value.lower()
        if low.startswith("error") or "permission denial" in low or "can't find service" in low:
            raise AdbError(f"cannot read Private DNS state: {value}")
    if not mode or mode == "null":
        mode = "opportunistic"
    if mode not in ("off", "opportunistic", "hostname"):
        raise AdbError(f"unexpected Private DNS mode: {mode!r}")
    if specifier == "null":
        specifier = ""
    return {"mode": mode, "specifier": specifier}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path: Path, default: Any, strict: bool = False) -> Any:
    """Read JSON. With strict=True, a corrupt or unreadable existing file raises StateError.

    State files must never be silently treated as empty: that would make `restore` forget what the
    tool disabled and leave the phone in a half-cleaned state.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default
    except OSError as exc:
        if strict:
            raise StateError(f"cannot read state file {path}: {exc}") from exc
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        if strict:
            raise StateError(
                f"state file {path} is corrupt: {exc}. Move it aside before continuing; do not delete it."
            ) from exc
        return default


def write_json(path: Path, data: Any) -> None:
    """Write JSON atomically: a temp file in the same folder, then `os.replace`.

    A crash or a full disk mid-write leaves the previous file intact instead of a truncated journal.
    """
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


APPLIED_PATH = STATE_DIR / "applied.json"
CHANGES_PATH = STATE_DIR / "changes.json"


# Over USB the ADB transport serial is the phone serial. Over Wi-Fi it is `IP:port` or an mDNS
# name (`adb-<serialno>-<suffix>._adb-tls-connect._tcp`) that changes between sessions, so local
# state is keyed by a hash of the phone's own serial number instead.
_NETWORK_SERIAL_RE = re.compile(r":\d+$")
_MDNS_SERIAL_RE = re.compile(r"^adb-(?P<serialno>.+)-[A-Za-z0-9]+(?: \(\d+\))?\._adb[A-Za-z-]*\._tcp\.?$")
# Serial numbers that many different phones report; they do not identify one phone.
_GENERIC_SERIALS = {"", "unknown", "0123456789abcdef"}


class _Identity(NamedTuple):
    key: str  # "sn-" + 16 hex chars
    read: str  # the serial number the phone reported via getprop, or ""
    migrate: Tuple[str, ...]  # raw keys older versions used that certainly mean this phone
    backup_serials: Tuple[str, ...]  # recorded serials an old backup may carry (read-only match)


_DEVICE_IDS: Dict[str, _Identity] = {}


def forget_device_keys() -> None:
    """Drop the per-process cache of transport serial -> device key."""
    _DEVICE_IDS.clear()


def _serialno(value: str) -> str:
    value = (value or "").strip()
    if value.lower() in _GENERIC_SERIALS or re.fullmatch(r"0+", value):
        return ""
    return value


def _is_network_serial(serial: str) -> bool:
    """True for a Wi-Fi transport: `IP:port`, `[IPv6]:port` or an mDNS service name."""
    return bool(_NETWORK_SERIAL_RE.search(serial)) or "._tcp" in serial


def _mdns_serialno(name: str) -> str:
    match = _MDNS_SERIAL_RE.match(name)
    return _serialno(match.group("serialno")) if match else ""


def _identity(serial: str, timeout: Optional[float] = None) -> _Identity:
    """Identify the phone behind a transport serial. Raises UnknownDeviceError if it cannot."""
    cached = _DEVICE_IDS.get(serial)
    if cached:
        return cached

    def prop(key: str) -> str:
        if timeout is None:
            return getprop(serial, key)
        return shell(f"getprop {key}", serial=serial, timeout=timeout).strip()

    read = _serialno(prop("ro.serialno")) or _serialno(prop("ro.boot.serialno"))
    value = read or _mdns_serialno(serial)
    usb = not _is_network_serial(serial)
    if not value and usb:
        value = serial
    if not value:
        raise UnknownDeviceError(
            "cannot identify this phone over Wi-Fi: it reports no serial number, so its backup and "
            "undo journal could not be matched to it. Connect it by USB and run the command again."
        )
    key = "sn-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
    # Never migrate a bare IP:port or another session's Wi-Fi name: a different phone may have
    # used it. Only the serial number itself and a USB transport serial are safe.
    migrate = tuple(dict.fromkeys(name for name in (value, serial if usb else "") if name and name != key))
    backup_serials = tuple(dict.fromkeys(name for name in (value, serial) if name != key))
    identity = _Identity(key, read, migrate, backup_serials)
    _DEVICE_IDS[serial] = identity
    return identity


def device_key(serial: str, timeout: Optional[float] = None) -> str:
    """A stable id for the physical phone behind an ADB transport serial, USB or Wi-Fi.

    Reads `ro.serialno` (then `ro.boot.serialno`), then the serial inside an mDNS transport name,
    then a USB transport serial. Only a hash is returned, so state files never hold a raw serial
    number. Raises AdbError when a Wi-Fi phone cannot be identified. `timeout` bounds each read.
    """
    return _identity(serial, timeout).key


def _load_devices(path: Path) -> Dict[str, Any]:
    data = read_json(path, {}, strict=True)
    if not isinstance(data, dict):
        raise StateError(f"state file {path} is corrupt: expected a JSON object")
    if not data:
        return {}
    if "devices" not in data:
        raise StateError(f"state file {path} uses an unsupported format; move it aside, do not delete it")
    devices = data.get("devices")
    if not isinstance(devices, dict):
        raise StateError(f"state file {path} is corrupt: 'devices' must be an object")
    return devices


def _merge_applied(current: Any, older: Any) -> Any:
    """Merge an older journal entry into the current one; the current record wins per package."""
    if not isinstance(older, dict) or not isinstance(older.get("packages", {}), dict):
        raise StateError(f"state file {APPLIED_PATH} is corrupt: an older entry for this phone is not a journal")
    if current is None:
        return older
    if not isinstance(current, dict):
        raise StateError(f"state file {APPLIED_PATH} is corrupt: the entry for this phone must be an object")
    packages = current.get("packages", {})
    if not isinstance(packages, dict):
        raise StateError(f"state file {APPLIED_PATH} is corrupt: packages for this phone must be an object")
    merged = {**older, **current}
    merged["packages"] = {**older.get("packages", {}), **packages}
    older_silenced, silenced = older.get("silenced", {}), current.get("silenced", {})
    if isinstance(older_silenced, dict) and isinstance(silenced, dict) and (older_silenced or silenced):
        merged["silenced"] = {**older_silenced, **silenced}
    return merged


def _merge_changes(current: Any, older: Any) -> Any:
    """Merge an older settings record into the current one; the current record wins per setting."""
    if not isinstance(older, dict) or not isinstance(current, (dict, type(None))):
        raise StateError(f"state file {CHANGES_PATH} is corrupt: changes for this phone must be an object")
    return {**older, **(current or {})}


def _phone_entries(path: Path, serial: str, merge: Callable[[Any, Any], Any]) -> Tuple[Dict[str, Any], str]:
    """Load a state file and move this phone's entries under older raw keys to its stable key.

    Older versions keyed entries by the transport serial. Moved: the phone's serial number, a USB
    transport serial, and an mDNS name whose serial equals the one the phone reports. A bare
    IP:port is never moved (another phone may have had it). Entries are merged, never dropped, and
    the file is rewritten only when something moved.
    """
    devices = _load_devices(path)
    identity = _identity(serial)
    key = identity.key
    found = [name for name in identity.migrate if name in devices]
    if identity.read:
        found += [
            name for name in devices
            if name not in found and name != key and _mdns_serialno(name) == identity.read
        ]
    if found:
        entry = devices.get(key)
        for name in found:
            entry = merge(entry, devices[name])
        for name in found:
            del devices[name]
        devices[key] = entry
        write_json(path, {"devices": devices})
    return devices, key


def load_applied(serial: str) -> Dict[str, Any]:
    """Changes this tool made on one phone, keyed by `device_key`, never shared between phones."""
    devices, key = _phone_entries(APPLIED_PATH, serial, _merge_applied)
    device = devices.get(key)
    if not isinstance(device, dict):
        return {"packages": {}}
    packages = device.get("packages", {})
    if not isinstance(packages, dict):
        raise StateError(f"state file {APPLIED_PATH} is corrupt: packages for this phone must be an object")
    device["packages"] = packages
    silenced = device.get("silenced", {})
    if not isinstance(silenced, dict):
        raise StateError(f"state file {APPLIED_PATH} is corrupt: silenced apps for this phone must be an object")
    device["silenced"] = silenced
    return device


def save_applied(serial: str, data: Dict[str, Any]) -> None:
    key = device_key(serial)
    devices = _load_devices(APPLIED_PATH)
    devices[key] = data
    write_json(APPLIED_PATH, {"devices": devices})


def load_changes(serial: str) -> Dict[str, Any]:
    """Settings (currently Private DNS) this tool changed on one phone, keyed by `device_key`."""
    devices, key = _phone_entries(CHANGES_PATH, serial, _merge_changes)
    device = devices.get(key)
    if device is None:
        return {}
    if not isinstance(device, dict):
        raise StateError(f"state file {CHANGES_PATH} is corrupt: changes for this phone must be an object")
    return device


def save_changes(serial: str, data: Dict[str, Any]) -> None:
    key = device_key(serial)
    devices = _load_devices(CHANGES_PATH)
    devices[key] = data
    write_json(CHANGES_PATH, {"devices": devices})


def _backup_is_for(meta: Dict[str, Any], key: str, legacy: Tuple[str, ...]) -> bool:
    recorded = meta.get("device_key")
    if recorded:
        return recorded == key
    # Backups made before the stable key recorded only the transport serial.
    return meta.get("serial") in legacy


def latest_backup(serial: Optional[str] = None) -> Tuple[Optional[Path], Optional[Dict[str, Any]]]:
    """Return (folder, meta) for the newest backup, optionally for the phone behind one serial."""
    if not BACKUP_DIR.exists():
        return None, None
    if serial:
        identity = _identity(serial)
        key, legacy = identity.key, identity.backup_serials
    else:
        key, legacy = "", ()
    candidates: List[Tuple[str, Path, Dict[str, Any]]] = []
    for meta_path in BACKUP_DIR.glob("*/meta.json"):
        meta = read_json(meta_path, None)
        if not isinstance(meta, dict):
            continue
        if serial and not _backup_is_for(meta, key, legacy):
            continue
        candidates.append((str(meta.get("timestamp", "")), meta_path.parent, meta))
    if not candidates:
        return None, None
    candidates.sort(key=lambda item: item[0])
    _, folder, meta = candidates[-1]
    return folder, meta


def slug(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-").lower()
    return cleaned or "phone"
