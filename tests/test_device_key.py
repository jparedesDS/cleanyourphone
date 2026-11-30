"""Local state follows the physical phone, not the ADB transport.

Over USB the transport serial is the phone serial. Over Wi-Fi it is `IP:port` or an mDNS name that
changes between sessions. The undo journal, the DNS record and the backup lookup must still find
the same phone. Uses the fake ADB transport from test_simulation; the serials are synthetic.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import adb  # noqa: E402
import profiles  # noqa: E402
import test_simulation as sim  # noqa: E402

USB = "ABC123"
WIFI_IP = "192.168.1.5:40001"
WIFI_MDNS = "adb-ABC123-x1y2z3._adb-tls-connect._tcp"
OLD_MDNS = "adb-ABC123-old999._adb-tls-connect._tcp"
BUILD = "BP2A.250705.008"
FINGERPRINT = "google/shiba/shiba:16/BP2A.250705.008/1234567:user/release-keys"
WELLBEING = "com.google.android.apps.wellbeing"
FEEDBACK = "com.google.android.feedback"
MUSIC = "com.google.android.apps.youtube.music"
RESTORE_HINT = (
    "If you made changes in an older session or over another connection, run "
    "`cleanyourphone restore --from-backup <backup-folder>`."
)


def stable(value: str) -> str:
    return "sn-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def pixel(serial: str = USB, serialno: str = USB) -> sim.FakeDevice:
    device = sim.device_for(
        profiles.load_profile("google-pixel-8"), serial=serial, build=BUILD, fingerprint=FINGERPRINT
    )
    device.props["ro.serialno"] = serialno
    return device


def devices_in(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))["devices"]


class StableKeyTests(unittest.TestCase):
    def test_same_phone_three_transports(self):
        device = pixel()
        with sim.simulated(device):
            for transport, package in ((USB, WELLBEING), (WIFI_IP, FEEDBACK), (WIFI_MDNS, MUSIC)):
                device.serial = transport
                code, out, err = sim.run_cli(device, "disable", package)
                self.assertEqual(code, 0, f"{transport}: {out}\n{err}")
            self.assertEqual(device.disabled, {WELLBEING, FEEDBACK, MUSIC})
            journal = devices_in(adb.APPLIED_PATH)
            self.assertEqual(list(journal), [stable(USB)])
            self.assertEqual(set(journal[stable(USB)]["packages"]), {WELLBEING, FEEDBACK, MUSIC})

            device.serial = WIFI_IP
            code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(device.disabled, set())
            self.assertEqual(list(devices_in(adb.APPLIED_PATH)), [stable(USB)])

    def test_state_files_hold_no_raw_serial(self):
        device = pixel()
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "disable", WELLBEING)
            self.assertEqual(code, 0, out + err)
            device.serial = WIFI_IP
            code, out, err = sim.run_cli(device, "dns", "set", "adguard")
            self.assertEqual(code, 0, out + err)
            for path in (adb.APPLIED_PATH, adb.CHANGES_PATH):
                text = path.read_text(encoding="utf-8")
                with self.subTest(path=path.name):
                    self.assertIn(stable(USB), text)
                    self.assertNotIn(USB, text)
                    self.assertNotIn("192.168.1.5", text)

    def test_old_usb_journal_migrates(self):
        device = pixel(serial=WIFI_IP)
        device.enabled.discard(WELLBEING)
        device.disabled.add(WELLBEING)
        other = {"packages": {"com.example.other": {"why": "manual"}}}
        with sim.simulated(device, backup=False):
            adb.write_json(
                adb.APPLIED_PATH,
                {"devices": {USB: {"packages": {WELLBEING: {"why": "manual"}}}, "OTHER9": other}},
            )
            self.assertIn(WELLBEING, adb.load_applied(WIFI_IP)["packages"])
            journal = devices_in(adb.APPLIED_PATH)
            self.assertEqual(set(journal), {stable(USB), "OTHER9"})
            self.assertEqual(journal["OTHER9"], other)
            self.assertIn(WELLBEING, journal[stable(USB)]["packages"])

            code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn(WELLBEING, device.disabled)

    def test_migration_merges_every_entry_for_the_phone(self):
        device = pixel(serial=WIFI_IP)
        with sim.simulated(device, backup=False):
            adb.write_json(
                adb.APPLIED_PATH,
                {
                    "devices": {
                        USB: {"packages": {WELLBEING: {"why": "usb"}}},
                        OLD_MDNS: {"packages": {FEEDBACK: {"why": "wifi"}}},
                        stable(USB): {"packages": {MUSIC: {"why": "stable"}, WELLBEING: {"why": "kept"}}},
                    }
                },
            )
            packages = adb.load_applied(WIFI_IP)["packages"]
            self.assertEqual(set(packages), {WELLBEING, FEEDBACK, MUSIC})
            self.assertEqual(packages[WELLBEING]["why"], "kept")
            self.assertEqual(list(devices_in(adb.APPLIED_PATH)), [stable(USB)])

    def test_ip_port_journal_is_never_moved_to_another_phone(self):
        phone_b = pixel(serial=WIFI_IP, serialno="BBB999")
        journal_a = {"packages": {WELLBEING: {"why": "phone A over Wi-Fi"}}}
        with sim.simulated(phone_b, backup=False):
            adb.write_json(adb.APPLIED_PATH, {"devices": {WIFI_IP: journal_a}})
            self.assertEqual(adb.load_applied(WIFI_IP)["packages"], {})
            self.assertEqual(devices_in(adb.APPLIED_PATH), {WIFI_IP: journal_a})
            phone_b.serial = USB_B = "BBB999"
            self.assertEqual(adb.load_applied(USB_B)["packages"], {})
            self.assertEqual(devices_in(adb.APPLIED_PATH)[WIFI_IP], journal_a)

    def test_mdns_journal_of_another_serial_is_not_moved(self):
        device = pixel(serial=WIFI_IP)
        other = "adb-OTHER9-q1w2e3._adb-tls-connect._tcp"
        entry = {"packages": {WELLBEING: {"why": "other phone"}}}
        with sim.simulated(device, backup=False):
            adb.write_json(adb.APPLIED_PATH, {"devices": {other: entry}})
            self.assertEqual(adb.load_applied(WIFI_IP)["packages"], {})
            self.assertEqual(devices_in(adb.APPLIED_PATH), {other: entry})

    def test_mdns_journal_is_not_moved_when_the_phone_reports_no_serial(self):
        device = pixel(serial=WIFI_MDNS, serialno="")
        entry = {"packages": {WELLBEING: {"why": "old session"}}}
        with sim.simulated(device, backup=False):
            adb.write_json(adb.APPLIED_PATH, {"devices": {OLD_MDNS: entry}})
            self.assertEqual(adb.load_applied(WIFI_MDNS)["packages"], {})
            self.assertEqual(devices_in(adb.APPLIED_PATH), {OLD_MDNS: entry})

    def test_non_object_stable_entry_is_corrupt(self):
        device = pixel(serial=WIFI_IP)
        with sim.simulated(device, backup=False):
            adb.write_json(
                adb.APPLIED_PATH,
                {"devices": {USB: {"packages": {WELLBEING: {}}}, stable(USB): "garbage"}},
            )
            with self.assertRaises(adb.StateError):
                adb.load_applied(WIFI_IP)
            self.assertIn(USB, devices_in(adb.APPLIED_PATH))

    def test_old_dns_record_migrates(self):
        device = pixel(serial=WIFI_MDNS)
        device.settings["private_dns_mode"] = "hostname"
        device.settings["private_dns_specifier"] = "dns.adguard-dns.com"
        with sim.simulated(device, backup=False):
            adb.write_json(
                adb.CHANGES_PATH,
                {"devices": {USB: {"dns": {"before": {"mode": "off", "specifier": ""}, "at": "t"}}}},
            )
            code, out, err = sim.run_cli(device, "dns", "restore")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(device.settings["private_dns_mode"], "off")
            self.assertEqual(devices_in(adb.CHANGES_PATH), {stable(USB): {}})

    def test_corrupt_journal_still_raises(self):
        device = pixel(serial=WIFI_IP)
        with sim.simulated(device, backup=False):
            adb.APPLIED_PATH.parent.mkdir(parents=True, exist_ok=True)
            adb.APPLIED_PATH.write_text("{not json", encoding="utf-8")
            with self.assertRaises(adb.StateError):
                adb.load_applied(WIFI_IP)
            self.assertEqual(adb.APPLIED_PATH.read_text(encoding="utf-8"), "{not json")
            adb.write_json(adb.APPLIED_PATH, {"devices": {USB: {"packages": ["not", "a", "map"]}}})
            with self.assertRaises(adb.StateError):
                adb.load_applied(WIFI_IP)
            self.assertIn(USB, devices_in(adb.APPLIED_PATH))

    def test_restore_with_no_record_points_to_from_backup(self):
        device = pixel(serial=WIFI_IP)
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "restore")
            self.assertEqual(code, 0, out + err)
            self.assertIn("Nothing to restore: no package was disabled by this tool.", out)
            self.assertIn(RESTORE_HINT, out)


class IdentifyPhoneTests(unittest.TestCase):
    def test_key_is_a_hash_of_the_serial_number(self):
        for transport in (USB, WIFI_IP, WIFI_MDNS):
            device = pixel(serial=transport)
            with sim.simulated(device, backup=False):
                with self.subTest(transport=transport):
                    self.assertEqual(adb.device_key(transport), stable(USB))

    def test_boot_serialno_is_the_fallback(self):
        device = pixel(serial=WIFI_IP, serialno="unknown")
        device.props["ro.boot.serialno"] = USB
        with sim.simulated(device, backup=False):
            self.assertEqual(adb.device_key(WIFI_IP), stable(USB))

    def test_serialno_missing_uses_mdns_name(self):
        device = pixel(serial=WIFI_MDNS, serialno="")
        with sim.simulated(device, backup=False):
            self.assertEqual(adb.device_key(WIFI_MDNS), stable(USB))

    def test_serialno_missing_uses_usb_serial(self):
        device = pixel(serial=USB, serialno="")
        with sim.simulated(device, backup=False):
            self.assertEqual(adb.device_key(USB), stable(USB))

    def test_cannot_identify_raises(self):
        device = pixel(serial=WIFI_IP, serialno="")
        with sim.simulated(device):
            with self.assertRaises(adb.AdbError) as caught:
                adb.device_key(WIFI_IP)
            self.assertIn("cannot identify", str(caught.exception))
            self.assertIn("USB", str(caught.exception))
            code, out, err = sim.run_cli(device, "disable", WELLBEING)
            self.assertEqual(code, 2)
            self.assertIn("cannot identify", err)
            self.assertEqual(device.disabled, set())
            self.assertFalse(adb.APPLIED_PATH.exists())

    def test_generic_serialno_is_not_an_identity(self):
        for generic in ("0123456789ABCDEF", "0123456789abcdef", "000000", "unknown", ""):
            with self.subTest(serialno=generic):
                device = pixel(serial=WIFI_IP, serialno=generic)
                with sim.simulated(device, backup=False):
                    with self.assertRaises(adb.AdbError):
                        adb.device_key(WIFI_IP)
                device = pixel(serial=WIFI_MDNS, serialno=generic)
                with sim.simulated(device, backup=False):
                    self.assertEqual(adb.device_key(WIFI_MDNS), stable(USB))
        device = pixel(serial="adb-0123456789ABCDEF-x1y2z3._adb-tls-connect._tcp", serialno="0123456789ABCDEF")
        with sim.simulated(device, backup=False):
            with self.assertRaises(adb.AdbError):
                adb.device_key(device.serial)

    def test_key_is_cached_per_transport(self):
        device = pixel(serial=WIFI_IP)
        with sim.simulated(device, backup=False):
            first = adb.device_key(WIFI_IP)
            device.props["ro.serialno"] = "ZZZ999"
            self.assertEqual(adb.device_key(WIFI_IP), first)
            adb.forget_device_keys()
            self.assertEqual(adb.device_key(WIFI_IP), stable("ZZZ999"))


class BackupLookupTests(unittest.TestCase):
    def test_backup_found_across_transports(self):
        device = pixel()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 0, out + err)
            meta_path = next(adb.BACKUP_DIR.glob("*/meta.json"))
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta["device_key"], stable(USB))
            for transport in (WIFI_IP, WIFI_MDNS):
                with self.subTest(transport=transport):
                    device.serial = transport
                    folder, _ = adb.latest_backup(transport)
                    self.assertEqual(folder, meta_path.parent)
            device.serial = WIFI_IP
            code, out, err = sim.run_cli(device, "disable", WELLBEING)
            self.assertEqual(code, 0, out + err)
            self.assertIn(WELLBEING, device.disabled)

    def test_old_backup_matched_by_serialno(self):
        device = pixel()
        with sim.simulated(device):  # writes a backup without device_key, recorded over USB
            device.serial = WIFI_MDNS
            folder, meta = adb.latest_backup(WIFI_MDNS)
            self.assertIsNotNone(folder)
            self.assertNotIn("device_key", meta)

    def test_backup_of_another_phone_is_ignored(self):
        device = pixel(serial=WIFI_IP)
        with sim.simulated(device):
            meta_path = next(adb.BACKUP_DIR.glob("*/meta.json"))
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["serial"] = "OTHER9"
            meta["device_key"] = stable("OTHER9")
            meta_path.write_text(json.dumps(meta), encoding="utf-8")
            self.assertEqual(adb.latest_backup(WIFI_IP), (None, None))


class UnidentifiedPhoneTests(unittest.TestCase):
    """IP:port and no serial number: read-only and recovery commands still work, writes refuse."""

    def phone(self) -> sim.FakeDevice:
        return pixel(serial=WIFI_IP, serialno="")

    def test_doctor_still_reports(self):
        device = self.phone()
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "doctor")
            self.assertEqual(code, 0, out + err)
            self.assertIn(
                "Backup ...... unknown (cannot identify this phone over Wi-Fi; connect by USB once)", out
            )
            self.assertIn("Profiles ....", out)
            self.assertIn("Auto-apply ..", out)

    def test_report_degrades_like_doctor(self):
        device = self.phone()
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "report")
            self.assertEqual(code, 0, out + err)
            self.assertIn("cannot identify this phone", out)
            self.assertIn("Report written to", out)
            report = Path(out.split("Report written to ", 1)[1].strip().splitlines()[0])
            text = report.read_text(encoding="utf-8")
            self.assertIn("unknown", text)
            self.assertNotIn(WIFI_IP, text)
            code, out, err = sim.run_cli(device, "--json", "report")
            self.assertEqual(code, 0, out + err)
            self.assertIs(json.loads(out[out.index("{"):])["identified"], False)

    def test_verify_warns_instead_of_aborting(self):
        device = self.phone()
        with sim.simulated(device):
            code, out, err = sim.run_cli(device, "verify")
            self.assertEqual(code, 0, out + err)
            self.assertIn("Recorded changes", out)
            self.assertIn("cannot identify", out)
            self.assertIn("Boot completed", out)

    def test_restore_from_backup_enables_without_recording(self):
        device = self.phone()
        with sim.simulated(device):
            device.enabled.discard(WELLBEING)
            device.disabled.add(WELLBEING)
            backup = adb.BACKUP_DIR / "2026-10-30T00-00-00"
            code, out, err = sim.run_cli(device, "restore", "--from-backup", str(backup), "--yes")
            self.assertEqual(code, 0, out + err)
            self.assertNotIn(WELLBEING, device.disabled)
            self.assertIn("not recorded", out)
            self.assertFalse(adb.APPLIED_PATH.exists())
            self.assertFalse(adb.CHANGES_PATH.exists())

    def test_writes_still_refuse(self):
        device = self.phone()
        with sim.simulated(device, backup=False):
            code, out, err = sim.run_cli(device, "backup")
            self.assertEqual(code, 2)
            self.assertIn("cannot identify", err)
            self.assertFalse(adb.BACKUP_DIR.exists())
            code, out, err = sim.run_cli(device, "dns", "set", "adguard")
            self.assertEqual(code, 2)
            self.assertIn("cannot identify", err)
            self.assertEqual(device.settings["private_dns_mode"], "off")
            self.assertFalse(adb.CHANGES_PATH.exists())


class AtomicWriteTests(unittest.TestCase):
    def test_failed_write_keeps_the_old_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "applied.json"
            adb.write_json(path, {"devices": {"sn-old": {"packages": {WELLBEING: {}}}}})
            before = path.read_text(encoding="utf-8")
            with mock.patch.object(adb.os, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    adb.write_json(path, {"devices": {}})
            self.assertEqual(path.read_text(encoding="utf-8"), before)
            self.assertEqual([item.name for item in Path(tmp).iterdir()], ["applied.json"])


if __name__ == "__main__":
    unittest.main()
