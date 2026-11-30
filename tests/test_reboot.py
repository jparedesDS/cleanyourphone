"""`cleanyourphone reboot --wait`: one restart, bounded waits, verify after, plain reasons.

Runs on the fake ADB transport with a fake clock: nothing sleeps and no real phone is needed.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import adb  # noqa: E402
import profiles  # noqa: E402
import reboot  # noqa: E402
import test_simulation as sim  # noqa: E402

FINGERPRINT = "google/shiba/shiba:16/BP2A.250705.008/1234567:user/release-keys"


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.slept = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        assert seconds >= 0
        self.now += seconds
        self.slept += seconds


class RebootingPhone:
    """Wraps a FakeDevice: `reboot` takes it away for `down` seconds, then `booting` more seconds
    with sys.boot_completed empty, then it is back. `state_after` replaces `device` when set.
    `locked`: seconds after boot until the first unlock (sys.user.0.ce_available=true); None: never."""

    def __init__(self, device, clock, down=20.0, booting=15.0, state_after="device", returns=True, locked=0.0,
                 vanish=None, vanish_state=None):
        self.device = device
        self.clock = clock
        self.down = down
        self.booting = booting
        self.state_after = state_after
        self.returns = returns
        self.locked = locked
        self.vanish = vanish  # seconds after boot when the USB transport goes away
        self.vanish_state = vanish_state  # ...or stays listed in this state (e.g. unauthorized)
        self.rebooted_at = None
        self.synced_at = None
        self.calls = []
        self.timeouts = []

    def phase(self):
        if self.rebooted_at is None:
            return "up"
        elapsed = self.clock.now - self.rebooted_at
        if elapsed < self.down or not self.returns:
            return "gone"
        if elapsed < self.down + self.booting:
            return "booting"
        return "up"

    def run(self, args, serial=None, timeout=120):
        self.calls.append(list(args))
        self.timeouts.append(timeout)
        assert timeout <= 180 + 1e-6, timeout
        if args == ["reboot"]:
            self.rebooted_at = self.clock.now
            return self.device.result(out="")
        if args == ["shell", "sync"]:
            self.synced_at = self.clock.now
            return self.device.result(out="")
        phase = self.phase()
        if self.vanish is not None and self.rebooted_at is not None and phase == "up" and self.clock.now >= (
                self.rebooted_at + self.down + self.booting + self.vanish):
            if args and args[0] == "devices":
                row = f"{self.device.serial}\t{self.vanish_state} product:test\n" if self.vanish_state else ""
                return self.device.result(out="List of devices attached\n" + row)
            return self.device.result(1, err="error: device unauthorized.\n" if self.vanish_state
                                      else f"error: device '{self.device.serial}' not found\n")
        if args and args[0] == "devices":
            if phase == "gone":
                return self.device.result(out="List of devices attached\n")
            state = self.state_after if self.rebooted_at is not None else "device"
            return self.device.result(out=f"List of devices attached\n{self.device.serial}\t{state} product:test\n")
        if args == ["shell", "getprop sys.user.0.ce_available"] and self.rebooted_at is not None:
            up = self.rebooted_at + self.down + self.booting
            unlocked = self.locked is not None and self.clock.now >= up + self.locked
            return self.device.result(out="true\n" if phase == "up" and unlocked else "\n")
        if args == ["shell", "getprop sys.boot_completed"]:
            if phase == "gone":
                return self.device.result(1, err="error: no devices/emulators found\n")
            return self.device.result(out="" if phase == "booting" else "1\n")
        return self.device.run(args, serial=serial, timeout=timeout)


def pixel(serial="ABC123"):
    device = sim.device_for(profiles.load_profile("google-pixel-8"), serial=serial, build="BP2A",
                            fingerprint=FINGERPRINT)
    return device


def run(phone_, clock, *args):
    with mock.patch.object(adb, "adb_run", side_effect=phone_.run), \
            mock.patch.object(reboot.time, "monotonic", clock.monotonic), \
            mock.patch.object(reboot.time, "sleep", clock.sleep):
        return sim.run_cli(phone_.device, *args)


class RebootTests(unittest.TestCase):
    def test_restarts_waits_and_verifies(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock)
            code, out, err = run(phone_, clock, "reboot", "--wait")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(phone_.calls[0], ["devices", "-l"])  # picking the phone, before the wait
        self.assertEqual(phone_.calls[1], ["shell", "getprop ro.serialno"])  # which phone, before the restart
        self.assertEqual(phone_.calls[2:4], [["shell", "sync"], ["reboot"]])
        self.assertEqual(phone_.calls.count(["reboot"]), 1)
        self.assertIn("The phone restarted", out)
        self.assertIn("Boot completed", out)  # verify ran after the restart
        self.assertGreaterEqual(clock.now - phone_.rebooted_at, phone_.down + phone_.booting)

    def test_json(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait")
        self.assertEqual(code, 0, out + err)
        data = json.loads(out[out.index("{"):])
        self.assertEqual(data["status"], "ok")
        self.assertIn("checks", data)
        self.assertIsNone(data["next"])

    def test_needs_wait(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock)
            code, out, err = run(phone_, clock, "reboot")
        self.assertEqual(code, 2)
        self.assertIn("--wait", err)
        self.assertNotIn(["reboot"], phone_.calls)

    def test_never_back_over_usb_times_out(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, returns=False)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--timeout", "60")
        self.assertEqual(code, 2)
        data = json.loads(out[out.index("{"):])
        self.assertEqual(data["status"], "timeout")
        self.assertIn("unlock", data["next"].lower())
        self.assertLessEqual(clock.now - phone_.synced_at, 60 + 1e-6)  # the settle pause is extra

    def test_wifi_drop_says_connect_qr(self):
        clock = Clock()
        device = pixel(serial="192.168.1.5:40001")
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, returns=False)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--timeout", "30")
        self.assertEqual(code, 2)
        data = json.loads(out[out.index("{"):])
        self.assertEqual(data["status"], "wifi_dropped")
        self.assertIn("cleanyourphone connect --qr", data["next"])
        self.assertIn("Wireless debugging", data["next"])

    def test_unauthorized_after_restart(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, state_after="unauthorized")
            code, out, err = run(phone_, clock, "reboot", "--wait", "--timeout", "90")
        self.assertEqual(code, 2)
        self.assertIn("unauthorized", out)
        self.assertIn("Unlock the phone and accept the prompt", out)

    def test_offline_after_restart(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, state_after="offline")
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--timeout", "90")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out[out.index("{"):])["status"], "offline")

    def test_every_adb_call_is_bounded_by_the_time_left(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, returns=False)
            run(phone_, clock, "reboot", "--wait", "--timeout", "25")
        waits = phone_.timeouts[1:]  # the first call picks the phone, before the wait starts
        self.assertTrue(all(t <= 25 for t in waits), waits)
        self.assertLessEqual(clock.now - phone_.synced_at, 25 + 1e-6)

    def test_not_fooled_before_the_phone_goes_down(self):
        """Right after `adb reboot` the phone can still answer boot_completed=1 for a moment."""
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, down=0.0, booting=0.0)
            code, out, err = run(phone_, clock, "reboot", "--wait")
        self.assertEqual(code, 0, out + err)
        self.assertGreaterEqual(clock.now - phone_.rebooted_at, reboot.MIN_DOWN)

    def test_verify_failure_after_restart(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            device.roles["DIALER"] = []
            phone_ = RebootingPhone(device, clock)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out[out.index("{"):])["status"], "verify_failed")

    def test_settles_before_restarting(self):
        """Android saves disabled-app and permission state with a delay: wait before sync/reboot."""
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock)
            start = clock.now
            code, out, err = run(phone_, clock, "reboot", "--wait", "--timeout", "60")
        self.assertEqual(code, 0, out + err)
        self.assertIn("Waiting 15 s so the phone saves the changes", out)
        self.assertGreaterEqual(phone_.synced_at - start, reboot.SETTLE)
        self.assertGreaterEqual(phone_.rebooted_at, phone_.synced_at)
        self.assertEqual(reboot.SETTLE, 15.0)

    def test_settle_is_outside_the_timeout(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, returns=False)
            run(phone_, clock, "reboot", "--wait", "--timeout", "30")
        self.assertAlmostEqual(clock.now - phone_.synced_at, 30, delta=1e-6)

    def test_wifi_offline_is_a_wifi_drop(self):
        clock = Clock()
        device = pixel(serial="192.168.1.5:40001")
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, state_after="offline")
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--timeout", "90")
        self.assertEqual(code, 2)
        data = json.loads(out[out.index("{"):])
        self.assertEqual(data["status"], "wifi_dropped")
        self.assertIn("cleanyourphone connect --qr", data["next"])

    def test_wifi_drop_ends_early(self):
        clock = Clock()
        device = pixel(serial="adb-ABC123-x1y2z3._adb-tls-connect._tcp")
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, returns=False)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out[out.index("{"):])["status"], "wifi_dropped")
        waited = clock.now - phone_.rebooted_at
        self.assertGreaterEqual(waited, reboot.WIFI_GIVE_UP)
        self.assertLess(waited, reboot.WIFI_GIVE_UP + 15)
        self.assertEqual(reboot.WIFI_GIVE_UP, 60.0)



UNLOCK = "Unlock the phone with your PIN, pattern or password."
UNLOCK_ES = "Desbloquea el móvil con tu PIN, patrón o contraseña."


class UnlockTests(unittest.TestCase):
    """After a restart the owner's storage stays closed until the first unlock (Android 9+)."""

    def polls(self, phone_):
        return phone_.calls.count(["shell", "getprop sys.user.0.ce_available"])

    def test_waits_for_the_first_unlock_then_verifies(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, locked=40.0)
            code, out, err = run(phone_, clock, "reboot", "--wait", "--lang", "en")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out.count(UNLOCK), 1)  # said once, however long the wait
        self.assertLess(out.index(UNLOCK), out.index("The phone restarted"))
        self.assertGreater(self.polls(phone_), 2)
        self.assertGreaterEqual(clock.now - phone_.rebooted_at, phone_.down + phone_.booting + 40.0)

    def test_already_unlocked_says_nothing(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock)
            code, out, err = run(phone_, clock, "reboot", "--wait", "--lang", "en")
        self.assertEqual(code, 0, out + err)
        self.assertNotIn(UNLOCK, out + err)
        self.assertEqual(self.polls(phone_), 1)

    def test_never_unlocked_is_locked_not_ok(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, locked=None)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--timeout", "90", "--lang", "es")
        self.assertEqual(code, 2)
        data = json.loads(out)  # stdout is only the JSON document
        self.assertEqual(data["status"], "locked")
        self.assertEqual(data["checks"], [])  # nothing verified, so no WARN to misread
        self.assertIn("Unlock the phone with your PIN, pattern or password", data["next"])
        self.assertIn("cleanyourphone verify", data["next"])
        self.assertEqual(err.count(UNLOCK_ES), 1)
        self.assertLessEqual(clock.now - phone_.synced_at, 90 + reboot.DEFAULT_UNLOCK_TIMEOUT + 1e-6)
        self.assertEqual(reboot.DEFAULT_UNLOCK_TIMEOUT, 180.0)

    def test_phone_vanishing_during_unlock_wait_is_disconnected(self):
        for state in (None, "offline"):
            with self.subTest(state=state):
                clock = Clock()
                device = pixel()
                with sim.simulated(device):
                    phone_ = RebootingPhone(device, clock, locked=None, vanish=10.0, vanish_state=state)
                    code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--unlock-timeout", "60")
                self.assertEqual(code, 2)
                data = json.loads(out)
                self.assertEqual(data["status"], "disconnected")
                self.assertEqual(data["checks"], [])
                self.assertIn("Allow USB debugging", data["next"])
                self.assertIn("cleanyourphone verify", data["next"])

    def test_unauthorized_during_unlock_wait_is_unauthorized(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, locked=None, vanish=10.0, vanish_state="unauthorized")
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--unlock-timeout", "60")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "unauthorized")

    def test_reachable_but_locked_stays_locked(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, locked=None)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--unlock-timeout", "30")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "locked")

    def test_unlock_wait_has_its_own_budget(self):
        """A slow boot must not eat the time the owner has to unlock."""
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, locked=100.0, booting=50.0)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--timeout", "90",
                                 "--unlock-timeout", "150")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads(out)["status"], "ok")

    def test_unlock_wait_is_bounded_by_unlock_timeout(self):
        clock = Clock()
        device = pixel()
        with sim.simulated(device):
            phone_ = RebootingPhone(device, clock, locked=None)
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait", "--timeout", "300",
                                 "--unlock-timeout", "45", "--lang", "en")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "locked")
        self.assertEqual(err.count(UNLOCK), 1)
        booted_by = phone_.rebooted_at + phone_.down + phone_.booting
        self.assertLessEqual(clock.now - booted_by, 45 + reboot.POLL + reboot.MIN_DOWN + 1e-6)

    def test_android_8_has_no_unlock_signal_and_is_not_waited_for(self):
        for sdk in ("27", ""):
            with self.subTest(sdk=sdk):
                clock = Clock()
                device = pixel()
                device.props["ro.build.version.sdk"] = sdk
                with sim.simulated(device):
                    phone_ = RebootingPhone(device, clock, locked=None)
                    code, out, err = run(phone_, clock, "--json", "reboot", "--wait")
                self.assertNotEqual(json.loads(out[out.index("{"):])["status"], "locked")
                self.assertEqual(self.polls(phone_), 0)
                self.assertNotIn(UNLOCK, out + err)

    def test_different_phone_is_not_asked_to_unlock(self):
        clock = Clock()
        device = pixel()
        phone_ = RebootingPhone(device, clock, locked=None)
        original = phone_.run

        def swap(args, serial=None, timeout=120):
            if phone_.rebooted_at is not None:
                device.props["ro.serialno"] = "ANOTHER-PHONE-9"
            return original(args, serial=serial, timeout=timeout)

        phone_.run = swap
        with sim.simulated(device):
            code, out, err = run(phone_, clock, "--json", "reboot", "--wait")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out[out.index("{"):])["status"], "different_phone")
        self.assertNotIn(UNLOCK, out + err)
        self.assertEqual(self.polls(phone_), 0)


if __name__ == "__main__":
    unittest.main()
