"""`cleanyourphone reboot --wait`: restart the phone once, wait for it, then verify.

It replaces raw `sleep`, `adb wait-for-device` and `getprop` polling in an agent's shell, which
often has no terminal and a fixed command timeout. Every wait is bounded: the whole command never
takes longer than `--timeout` seconds before `verify`, and each adb call gets at most the time left.

The command first waits SETTLE seconds (outside `--timeout`) so Android saves the changes.
Outcomes (`status` in `--json`): `ok`; `verify_failed` (exit 1); `offline`, `unauthorized`,
`wifi_dropped`, `timeout` or `different_phone` (exit 2), each with a plain `message` and the
`next` step. `different_phone`: the phone that came back has another `adb.device_key`, so nothing
is verified and the caller must stop (the app ends its test round).
"""

from __future__ import annotations

import argparse
import time
from typing import Any, Dict, List, Optional

try:  # imported as tools.reboot
    from . import adb, checks, ui
except ImportError:  # run as tools/phone.py
    import adb  # type: ignore
    import checks  # type: ignore
    import ui  # type: ignore

DEFAULT_TIMEOUT = 180.0
POLL = 3.0  # seconds between checks
CALL = 10.0  # at most this long for one adb call while waiting
MIN_DOWN = 10.0  # a phone seen "up" sooner than this after `adb reboot` may not have gone down yet
# Android writes the disabled-app and permission state to disk with a delay; restarting at once can
# bring apps back. This pause comes before `sync` and is not counted in `--timeout`.
SETTLE = 15.0
# Over Wi-Fi the transport rarely comes back by itself: once the phone went down and has stayed
# missing or offline this long, stop waiting and say so.
WIFI_GIVE_UP = 60.0

NEXT = {
    "offline": "Unlock the phone and wait a moment, then run: cleanyourphone verify",
    "unauthorized": "Unlock the phone and accept the prompt 'Allow USB debugging?' (tick 'Always allow'), "
                    "then run: cleanyourphone verify",
    "wifi_dropped": "On the phone, turn Wireless debugging on again, then run `cleanyourphone connect --qr` "
                    "and `cleanyourphone verify`.",
    "timeout": "Unlock the phone. If it is still on the maker's logo after 5 minutes, open "
               "references/recovery.md (safe mode). If it is on the lock screen, run: cleanyourphone verify",
    "different_phone": "Connect the phone you were cleaning, then run: cleanyourphone verify",
}
MESSAGE = {
    "offline": "The phone came back but the connection is offline.",
    "unauthorized": "The phone came back but is not authorised for debugging (unauthorized).",
    "wifi_dropped": "The Wi-Fi connection dropped at the restart, as it usually does.",
    "timeout": "The phone did not come back in time.",
    "different_phone": "This is not the same phone. Connect the phone you were cleaning.",
}


def _left(deadline: float) -> float:
    return deadline - time.monotonic()


def _state(serial: str, deadline: float) -> Optional[str]:
    """This transport's state in `adb devices`, or None when it is not listed or adb did not answer."""
    budget = min(CALL, _left(deadline))
    if budget <= 0:
        return None
    try:
        found = adb.devices(timeout=budget)
    except adb.AdbError:
        return None
    match = next((item for item in found if item["serial"] == serial), None)
    return match["state"] if match else None


def _booted(serial: str, deadline: float) -> bool:
    budget = min(CALL, _left(deadline))
    if budget <= 0:
        return False
    try:
        result = adb.adb_run(["shell", "getprop sys.boot_completed"], serial=serial,
                             timeout=budget)
    except adb.AdbError:
        return False
    return result.returncode == 0 and (result.stdout or "").strip() == "1"


def wait_for_boot(serial: str, timeout: float) -> str:
    """Settle, restart and wait. Returns `ok`, `offline`, `unauthorized`, `wifi_dropped` or `timeout`."""
    time.sleep(SETTLE)
    network = adb._is_network_serial(serial)
    deadline = time.monotonic() + timeout
    for args in (["shell", "sync"], ["reboot"]):
        budget = min(30.0, _left(deadline))
        if budget <= 0:
            return "timeout"
        try:
            result = adb.adb_run(args, serial=serial, timeout=budget)
        except adb.AdbError:
            if args == ["reboot"]:
                raise
            result = None  # a failed sync is no reason not to restart
        if args == ["reboot"] and result is not None and result.returncode != 0:
            raise adb.AdbError(f"the phone refused to restart: {(result.stderr or result.stdout).strip()}")
    started = time.monotonic()
    went_down = False
    gone_since: Optional[float] = None
    last: Optional[str] = None
    while _left(deadline) > 0:
        state = _state(serial, deadline)
        last = state
        if state == "device":
            gone_since = None
        elif gone_since is None:
            gone_since = time.monotonic()
        if network and gone_since is not None and time.monotonic() - gone_since >= WIFI_GIVE_UP:
            return "wifi_dropped"
        if state == "device":
            if _booted(serial, deadline):
                if went_down or time.monotonic() - started >= MIN_DOWN:
                    return "ok"
            else:
                went_down = True
        else:
            went_down = True
        pause = min(POLL, _left(deadline))
        if pause > 0:
            time.sleep(pause)
    if network and last != "device":
        return "wifi_dropped"
    if last in ("offline", "unauthorized"):
        return last
    return "timeout"


def _device_key(serial: str) -> Optional[str]:
    """This transport's phone, read fresh (not from the per-process cache), or None if unreadable."""
    adb.forget_device_keys()
    try:
        return adb.device_key(serial, timeout=CALL)
    except adb.AdbError:
        return None


def cmd_reboot(args: argparse.Namespace) -> int:
    if not getattr(args, "wait", False):
        ui.die("use `cleanyourphone reboot --wait`: it restarts the phone once, waits and verifies.")
    serial = adb.pick_serial(args.serial)
    timeout = float(args.timeout)
    want_json = bool(getattr(args, "json", False))
    if not want_json:
        print(f"Waiting {int(SETTLE)} s so the phone saves the changes...", flush=True)
        print(f"Then restarting the phone and waiting up to {int(timeout)} s for it to come back.", flush=True)
    before = _device_key(serial)
    status = wait_for_boot(serial, timeout)
    # The same transport can bring back another phone (a reused Wi-Fi address, a cable swap).
    # A phone identified before must be identified again as the same one; otherwise stop.
    if status == "ok" and before is not None and _device_key(serial) != before:
        status = "different_phone"
    result: Dict[str, Any] = {"status": status, "message": None, "next": None, "checks": []}
    code = 0
    if status == "ok":
        found: List[Dict[str, str]] = checks.verify_checks(serial)
        result["checks"] = found
        if checks.has_failures(found):
            result.update(status="verify_failed", message="The phone restarted, but a check failed.",
                          next="Keep ADB open and open references/recovery.md.")
            code = 1
        else:
            result["message"] = "The phone restarted and every check passed."
        if not want_json:
            print("The phone restarted. Checking it now:")
            checks.print_checks(found)
    else:
        result.update(message=MESSAGE[status], next=NEXT[status])
        code = 2
    if want_json:
        ui.print_json(result)
    else:
        if status != "ok":
            print(f"{status}: {result['message']}")
        if result["next"]:
            print(f"Next: {result['next']}")
    return code


def add_subparsers(sub: argparse._SubParsersAction, seconds) -> None:
    cmd = sub.add_parser("reboot", help="restart the phone once, wait for it and verify (use --wait)")
    cmd.add_argument("--wait", action="store_true", help="wait for the phone to come back, then verify")
    cmd.add_argument("--timeout", type=seconds, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                     help=f"seconds to wait for the phone (default {int(DEFAULT_TIMEOUT)})")
    cmd.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    cmd.set_defaults(func=cmd_reboot)
