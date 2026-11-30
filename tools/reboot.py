"""`cleanyourphone reboot --wait`: restart the phone once, wait for it, then verify.

It replaces raw `sleep`, `adb wait-for-device` and `getprop` polling in an agent's shell, which
often has no terminal and a fixed command timeout. Every wait is bounded: the phone gets `--timeout` seconds to boot, then the owner gets
`--unlock-timeout` seconds of their own to unlock it, before `verify`; each adb call gets at most the
time left.

The command first waits SETTLE seconds (outside `--timeout`) so Android saves the changes.
Outcomes (`status` in `--json`): `ok`; `verify_failed` (exit 1); `offline`, `unauthorized`,
`wifi_dropped`, `timeout`, `different_phone`, `disconnected` or `locked` (exit 2), each with a plain `message` and
the `next` step. `different_phone`: the phone that came back has another `adb.device_key`, so nothing
is verified and the caller must stop (the app ends its test round). `locked`: the phone booted but
was not unlocked once within `--unlock-timeout`; until then its apps' storage is closed and the SMS
app, for one, cannot be read, so nothing is verified. `disconnected`: the phone booted but its USB
transport was gone (or offline) when the unlock budget ended, so it cannot be said whether it was
unlocked; `unauthorized` is returned instead when adb lists it as such.
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Any, Callable, Dict, List, Optional

try:  # imported as tools.reboot
    from . import adb, checks, connect_text, ui
except ImportError:  # run as tools/phone.py
    import adb  # type: ignore
    import checks  # type: ignore
    import connect_text  # type: ignore
    import ui  # type: ignore

DEFAULT_TIMEOUT = 180.0
DEFAULT_UNLOCK_TIMEOUT = 180.0  # after boot completes; not shared with the boot wait
POLL = 3.0  # seconds between checks
CALL = 10.0  # at most this long for one adb call while waiting
MIN_DOWN = 10.0  # a phone seen "up" sooner than this after `adb reboot` may not have gone down yet
# Android writes the disabled-app and permission state to disk with a delay; restarting at once can
# bring apps back. This pause comes before `sync` and is not counted in `--timeout`.
SETTLE = 15.0
# Over Wi-Fi the transport rarely comes back by itself: once the phone went down and has stayed
# missing or offline this long, stop waiting and say so.
WIFI_GIVE_UP = 60.0
# `sys.user.0.ce_available` is "true" once the owner's storage is open: from the first unlock after a
# restart, or at boot on a phone without file-based encryption. frameworks/base
# services/core/java/com/android/server/pm/UserDataPreparer.java sets it from Android 9 (absent at
# android-8.1.0_r1, present at android-9.0.0_r1 through android-16.0.0_r1); init.rc clears it at
# shutdown. Older phones have no such signal and are not waited for.
UNLOCK_SDK = 28
UNLOCK_PROP = "sys.user.0.ce_available"
UNLOCK_TEXT = {
    "en": "Unlock the phone with your PIN, pattern or password.",
    "es": "Desbloquea el móvil con tu PIN, patrón o contraseña.",
}

NEXT = {
    "offline": "Unlock the phone and wait a moment, then run: cleanyourphone verify",
    "unauthorized": "Unlock the phone and accept the prompt 'Allow USB debugging?' (tick 'Always allow'), "
                    "then run: cleanyourphone verify",
    "wifi_dropped": "On the phone, turn Wireless debugging on again, then run `cleanyourphone connect --qr` "
                    "and `cleanyourphone verify`.",
    "timeout": "Unlock the phone. If it is still on the maker's logo after 5 minutes, open "
               "references/recovery.md (safe mode). If it is on the lock screen, run: cleanyourphone verify",
    "different_phone": "Connect the phone you were cleaning, then run: cleanyourphone verify",
    "locked": "Unlock the phone with your PIN, pattern or password, then run: cleanyourphone verify",
    "disconnected": "The phone is not connected. Check the cable, unlock the phone and accept 'Allow USB debugging' "
                    "if it asks, then run: cleanyourphone verify",
}
MESSAGE = {
    "offline": "The phone came back but the connection is offline.",
    "unauthorized": "The phone came back but is not authorised for debugging (unauthorized).",
    "wifi_dropped": "The Wi-Fi connection dropped at the restart, as it usually does.",
    "timeout": "The phone did not come back in time.",
    "different_phone": "This is not the same phone. Connect the phone you were cleaning.",
    "locked": "The phone restarted but was not unlocked in time, so it could not be checked.",
    "disconnected": "The phone restarted but it dropped off the USB connection, so it could not be checked.",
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


def _getprop(serial: str, name: str, deadline: float) -> Optional[str]:
    """One property, or None when adb did not answer in the time left."""
    budget = min(CALL, _left(deadline))
    if budget <= 0:
        return None
    try:
        result = adb.adb_run(["shell", f"getprop {name}"], serial=serial, timeout=budget)
    except adb.AdbError:
        return None
    return (result.stdout or "").strip() if result.returncode == 0 else None


def _unreachable(serial: str) -> str:
    """Why adb did not answer: `unauthorized`, `disconnected` (not listed, offline, adb down), or
    `locked` when the transport is listed as `device` (a slow answer, not a missing phone)."""
    state = _state(serial, time.monotonic() + CALL)
    if state == "unauthorized":
        return "unauthorized"
    return "locked" if state == "device" else "disconnected"


def wait_for_unlock(serial: str, deadline: float, tell: Callable[[], None]) -> str:
    """After boot, wait for the first unlock. Returns `ok`, `locked` (time ran out, phone answering),
    `unauthorized` or `disconnected` (time ran out and the last poll found the phone missing, offline
    or not authorised).

    Android 8 and older, or an unreadable SDK, are not waited for: `verify` still reports what it
    cannot read there. `tell` runs once, the first time the phone is found locked.
    """
    try:
        sdk = int(_getprop(serial, "ro.build.version.sdk", deadline) or 0)
    except ValueError:
        sdk = 0
    if sdk < UNLOCK_SDK:
        return "ok"
    told = False
    reach = "locked"
    while _left(deadline) > 0:
        value = _getprop(serial, UNLOCK_PROP, deadline)
        if value == "true":
            return "ok"
        reach = "locked" if value is not None else _unreachable(serial)
        if not told:
            tell()
            told = True
        pause = min(POLL, _left(deadline))
        if pause > 0:
            time.sleep(pause)
    return reach


def wait_for_boot(serial: str, timeout: float, after_boot: Optional[Callable[[], str]] = None) -> str:
    """Settle, restart and wait. Returns `ok`, `offline`, `unauthorized`, `wifi_dropped` or `timeout`.

    Once the phone has booted, `after_boot()` (when given) decides the status, with its own time:
    `cmd_reboot` checks it is the same phone, then waits for the first unlock.
    """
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
                    return after_boot() if after_boot else "ok"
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
    unlock_timeout = float(getattr(args, "unlock_timeout", DEFAULT_UNLOCK_TIMEOUT))
    want_json = bool(getattr(args, "json", False))
    lang = connect_text.pick_lang(getattr(args, "lang", None))
    if not want_json:
        print(f"Waiting {int(SETTLE)} s so the phone saves the changes...", flush=True)
        print(f"Then restarting the phone and waiting up to {int(timeout)} s for it to come back, "
              f"and up to {int(unlock_timeout)} s more for you to unlock it.", flush=True)

    def ask_unlock() -> None:
        # With --json, stdout stays one JSON document: the request goes to stderr.
        print(UNLOCK_TEXT[lang], file=sys.stderr if want_json else sys.stdout, flush=True)

    before = _device_key(serial)

    def after_boot() -> str:
        # The same transport can bring back another phone (a reused Wi-Fi address, a cable swap).
        # A phone identified before must be identified again as the same one; otherwise stop,
        # before asking anyone to unlock it.
        if before is not None and _device_key(serial) != before:
            return "different_phone"
        return wait_for_unlock(serial, time.monotonic() + unlock_timeout, ask_unlock)

    status = wait_for_boot(serial, timeout, after_boot=after_boot)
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
    cmd.add_argument("--unlock-timeout", type=seconds, default=DEFAULT_UNLOCK_TIMEOUT, metavar="SECONDS",
                     help=f"seconds to wait, after the restart, for the first unlock (default {int(DEFAULT_UNLOCK_TIMEOUT)})")
    cmd.add_argument("--lang", choices=["en", "es"], default=None,
                     help="language of the unlock request (default: system)")
    cmd.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    cmd.set_defaults(func=cmd_reboot)
