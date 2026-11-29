import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import connect  # noqa: E402


class HelpersTest(unittest.TestCase):
    def test_parse_adb_version(self):
        text = "Android Debug Bridge version 1.0.41\nVersion 35.0.2-12147458\nInstalled as C:/x/adb.exe\n"
        self.assertEqual(connect.parse_adb_version(text), (35, 0, 2))
        self.assertEqual(connect.parse_adb_version("Version 30.0.5-6877874"), (30, 0, 5))
        self.assertIsNone(connect.parse_adb_version("nonsense"))
        self.assertEqual(connect.MIN_WIFI_ADB, (31, 0, 0))

    def test_parse_mdns(self):
        text = (
            "List of discovered mdns services\n"
            "cyp-abcd1234\t_adb-tls-pairing._tcp.\t192.168.1.42:37123\n"
            "adb-XYZ-1a2b3c\t_adb-tls-connect._tcp\t192.168.1.42:37099\n"
        )
        self.assertEqual(
            connect.parse_mdns(text),
            [
                connect.MdnsEntry("cyp-abcd1234", "_adb-tls-pairing._tcp", "192.168.1.42", 37123),
                connect.MdnsEntry("adb-XYZ-1a2b3c", "_adb-tls-connect._tcp", "192.168.1.42", 37099),
            ],
        )
        spaced = "cyp-x   _adb-tls-pairing._tcp.   10.0.0.5:4000\n"
        self.assertEqual(connect.parse_mdns(spaced)[0].host, "10.0.0.5")
        v6 = "n\t_adb-tls-connect._tcp\t[fe80::1]:5555\n"
        entry = connect.parse_mdns(v6)[0]
        self.assertEqual((entry.host, entry.port), ("fe80::1", 5555))
        bad = "garbage\nonly two\tfields\nn\t_adb-tls-connect._tcp\thost-without-port\nn\ts\t1.2.3.4:notaport\n"
        self.assertEqual(connect.parse_mdns(bad), [])

    def test_usb_code(self):
        for state, code in (("device", "connected"), ("unauthorized", "usb_unauthorized"), ("offline", "usb_offline")):
            self.assertEqual(connect.usb_code({"serial": "X", "state": state, "details": ""}), code)
        row = {"serial": "X", "state": "no", "details": "permissions (user in plugdev group; are your udev rules wrong?)"}
        self.assertEqual(connect.usb_code(row), "usb_no_permission")

    def test_online_phones_dedupes_wifi_twin(self):
        ip = {"serial": "192.168.1.42:37099", "state": "device", "details": "product:a model:Pixel_8 device:b"}
        mdns = {"serial": "adb-XYZ-1a2b3c._adb-tls-connect._tcp", "state": "device", "details": "product:a model:Pixel_8 device:b"}
        usb = {"serial": "ABC123", "state": "device", "details": "usb:1-1 model:SM_S918B"}
        self.assertEqual(connect.online_phones([ip, mdns]), [ip])
        self.assertEqual(connect.online_phones([mdns, ip]), [ip])
        self.assertEqual(connect.online_phones([ip, mdns, usb]), [ip, usb])
        off = {"serial": "Z", "state": "offline", "details": "model:Q"}
        self.assertEqual(connect.online_phones([off]), [])
        usb2 = {"serial": "DEF456", "state": "device", "details": "usb:1-2 model:SM_S918B"}
        self.assertEqual(len(connect.online_phones([usb, usb2])), 2)

    def test_phone_label(self):
        self.assertEqual(
            connect.phone_label({"serial": "1.2.3.4:5555", "state": "device", "details": "model:Pixel_8"}),
            {"serial": "1.2.3.4:5555", "model": "Pixel_8", "transport": "wifi"},
        )
        self.assertEqual(
            connect.phone_label({"serial": "adb-X._adb-tls-connect._tcp", "state": "device", "details": ""})["transport"],
            "wifi",
        )
        label = connect.phone_label({"serial": "ABC", "state": "device", "details": "usb:1 model:SM_A1"})
        self.assertEqual((label["transport"], label["model"]), ("usb", "SM_A1"))

    def test_vendor_ids(self):
        self.assertIn("18d1", connect.ANDROID_VENDOR_IDS)
        self.assertEqual(len(connect.ANDROID_VENDOR_IDS), 12)

    def test_diagnose_windows(self):
        adb_bad = {"Class": "AndroidUsbDeviceClass", "FriendlyName": "ADB Interface", "ConfigManagerErrorCode": 28}
        wpd = {"Class": "WPD", "FriendlyName": "Pixel 8", "ConfigManagerErrorCode": 0}
        adb_ok = {"Class": "AndroidUsbDeviceClass", "FriendlyName": "ADB Interface", "ConfigManagerErrorCode": 0}
        self.assertEqual(connect.diagnose_windows(json.dumps([adb_bad])), "usb_driver_missing")
        self.assertEqual(connect.diagnose_windows(json.dumps(adb_bad)), "usb_driver_missing")
        self.assertEqual(connect.diagnose_windows(json.dumps([wpd])), "usb_debugging_off")
        self.assertEqual(connect.diagnose_windows(json.dumps([adb_ok])), "usb_not_seen")
        self.assertEqual(connect.diagnose_windows(json.dumps([adb_ok, wpd])), "usb_not_seen")
        self.assertEqual(connect.diagnose_windows(json.dumps([wpd, adb_bad])), "usb_driver_missing")
        sd = {"Class": "WPD", "FriendlyName": "SD Card Reader", "ConfigManagerErrorCode": 0}
        self.assertEqual(connect.diagnose_windows(json.dumps([sd])), "usb_not_seen")
        for text in ("[]", "", "{not json", "null", "[1, 2]"):
            self.assertEqual(connect.diagnose_windows(text), "usb_not_seen")

    def test_diagnose_macos(self):
        self.assertEqual(connect.diagnose_macos("Pixel:\n  Vendor ID: 0x18d1  (Google Inc.)\n"), "usb_debugging_off")
        self.assertEqual(connect.diagnose_macos("Hub:\n  Vendor ID: 0x05ac  (Apple Inc.)\n"), "usb_not_seen")
        self.assertEqual(connect.diagnose_macos(""), "usb_not_seen")

    def test_diagnose_linux(self):
        self.assertEqual(connect.diagnose_linux(["1d6b", "2717"]), "usb_debugging_off")
        self.assertEqual(connect.diagnose_linux(["1D6B", "18D1"]), "usb_debugging_off")
        self.assertEqual(connect.diagnose_linux(["1d6b"]), "usb_not_seen")


if __name__ == "__main__":
    unittest.main()
