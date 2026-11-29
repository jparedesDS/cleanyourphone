"""Connect helpers: parse adb output and diagnose USB problems.

Pure functions only: no subprocess, no network. The connect flow lives further down this module.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

MIN_WIFI_ADB = (31, 0, 0)

ANDROID_VENDOR_IDS = frozenset(
    {
        "18d1",  # Google
        "04e8",  # Samsung
        "2717",  # Xiaomi
        "2a70",  # OnePlus
        "22b8",  # Motorola
        "22d9",  # OPPO / realme
        "12d1",  # Huawei
        "0fce",  # Sony
        "1004",  # LG
        "0bb4",  # HTC
        "2d95",  # vivo
        "29a9",  # Nothing
    }
)

_VERSION_RE = re.compile(r"^Version\s+(\d+)\.(\d+)\.(\d+)", re.MULTILINE)


def parse_adb_version(text: str) -> Optional[Tuple[int, int, int]]:
    """Platform-Tools version from the `Version X.Y.Z-...` line of `adb version`."""
    match = _VERSION_RE.search(text or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


@dataclass(frozen=True)
class MdnsEntry:
    name: str
    service: str
    host: str
    port: int


def parse_mdns(text: str) -> List[MdnsEntry]:
    """Parse `adb mdns services`; malformed lines are skipped."""
    found: List[MdnsEntry] = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) != 3 or not parts[1].startswith("_"):
            continue
        name, service, address = parts
        host, sep, port = address.rpartition(":")
        if not sep or not host or not port.isdigit():
            continue
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]
        found.append(MdnsEntry(name, service.rstrip("."), host, int(port)))
    return found


def usb_code(row: Dict[str, str]) -> str:
    state = row.get("state", "")
    if state == "device":
        return "connected"
    if state == "unauthorized":
        return "usb_unauthorized"
    if state == "offline":
        return "usb_offline"
    if state == "no" and (row.get("details") or "").startswith("permissions"):
        return "usb_no_permission"
    return "usb_offline"


def _model(row: Dict[str, str]) -> str:
    match = re.search(r"\bmodel:(\S+)", row.get("details") or "")
    return match.group(1) if match else ""


def _is_mdns_serial(serial: str) -> bool:
    return "._adb-tls-connect" in serial


def _is_ip_serial(serial: str) -> bool:
    return ":" in serial and not _is_mdns_serial(serial)


def online_phones(rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Rows in state `device`. A Wi-Fi IP:port row and an mDNS row of the same model collapse
    into one (the IP:port row is kept). USB rows are never collapsed."""
    online = [row for row in rows if row.get("state") == "device"]
    ip_models = {_model(row) for row in online if _is_ip_serial(row["serial"]) and _model(row)}
    kept: List[Dict[str, str]] = []
    for row in online:
        if _is_mdns_serial(row["serial"]):
            model = _model(row)
            if model and model in ip_models:
                continue
        kept.append(row)
    return kept


def phone_label(row: Dict[str, str]) -> Dict[str, str]:
    serial = row.get("serial", "")
    wifi = ":" in serial or "._adb-tls-connect" in serial
    return {"serial": serial, "model": _model(row), "transport": "wifi" if wifi else "usb"}


def _adb_entry(entry: Dict[str, Any]) -> bool:
    cls = str(entry.get("Class") or "").lower()
    name = str(entry.get("FriendlyName") or "").lower()
    return "android" in cls or "adb" in name


_NON_PHONE_WPD = ("card reader", "sd card", "memory card", "camera", "printer", "scanner", "webcam", "reader")


def diagnose_windows(pnp_json: str) -> str:
    """Classify `Get-PnpDevice ... | ConvertTo-Json` output."""
    try:
        data = json.loads(pnp_json) if (pnp_json or "").strip() else []
    except ValueError:
        return "usb_not_seen"
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return "usb_not_seen"
    entries = [item for item in data if isinstance(item, dict)]

    def code(entry: Dict[str, Any]) -> int:
        try:
            return int(entry.get("ConfigManagerErrorCode") or 0)
        except (TypeError, ValueError):
            return 0

    if any(_adb_entry(entry) and code(entry) != 0 for entry in entries):
        return "usb_driver_missing"
    if any(_adb_entry(entry) for entry in entries):
        return "usb_not_seen"
    for entry in entries:
        name = str(entry.get("FriendlyName") or "").lower()
        if str(entry.get("Class") or "").upper() == "WPD" and not any(w in name for w in _NON_PHONE_WPD):
            return "usb_debugging_off"
    return "usb_not_seen"


def diagnose_macos(profiler_text: str) -> str:
    """Classify `system_profiler SPUSBDataType` output."""
    for match in re.finditer(r"Vendor ID:\s*0x([0-9a-fA-F]{4})", profiler_text or ""):
        if match.group(1).lower() in ANDROID_VENDOR_IDS:
            return "usb_debugging_off"
    return "usb_not_seen"


def diagnose_linux(vendor_ids: List[str]) -> str:
    """Classify the USB vendor ids found in sysfs / lsusb."""
    if any((vid or "").strip().lower() in ANDROID_VENDOR_IDS for vid in vendor_ids):
        return "usb_debugging_off"
    return "usb_not_seen"
