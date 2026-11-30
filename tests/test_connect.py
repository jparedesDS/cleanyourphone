import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import adb  # noqa: E402
import connect  # noqa: E402
import connect_text  # noqa: E402
import phone  # noqa: E402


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


class FindAdbTest(unittest.TestCase):
    def find_in(self, local):
        env = {"LOCALAPPDATA": str(local), "PATH": ""}
        with mock.patch.dict(adb.os.environ, env), mock.patch.object(adb.shutil, "which", return_value=None), \
                mock.patch.object(adb.Path, "home", return_value=Path(local) / "home"):
            adb.os.environ.pop("ADB", None)
            return adb.find_adb()

    def test_finds_winget_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "Microsoft" / "WinGet" / "Links" / "adb.exe"
            link.parent.mkdir(parents=True)
            link.write_text("")
            self.assertEqual(self.find_in(tmp), str(link))

    def test_finds_winget_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "Microsoft" / "WinGet" / "Packages"
            package = package / "Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe"
            exe = package / "platform-tools" / "adb.exe"
            exe.parent.mkdir(parents=True)
            exe.write_text("")
            self.assertEqual(self.find_in(tmp), str(exe))


VERSION_OK = "Android Debug Bridge version 1.0.41\nVersion 35.0.2-12147458\n"
VERSION_OLD = "Android Debug Bridge version 1.0.41\nVersion 30.0.5-6877874\n"
HEADER = "List of devices attached\n"
USB_ROW = "ABC123         device usb:1-1 product:x model:SM_S918B device:y transport_id:1\n"
WIFI_IP_ROW = "192.168.1.42:37099 device product:a model:Pixel_8 device:b transport_id:2\n"
WIFI_MDNS_ROW = "adb-XYZ-1a2b3c._adb-tls-connect._tcp device product:a model:Pixel_8 device:b transport_id:3\n"
MDNS_OK = "mdns daemon version [Openscreen discovery 0.0.0]\n"
SERVICES = "List of discovered mdns services\n"
WPD_SAMPLE = json.dumps([
    {"Class": "USB", "FriendlyName": "USB Root Hub (USB 3.0)", "ConfigManagerErrorCode": 0},
    {"Class": "WPD", "FriendlyName": "Pixel 8", "ConfigManagerErrorCode": 0},
])


def proc(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess(["adb"], returncode, stdout, stderr)


class FakeAdb:
    """Scripted adb: a queue of responses per command; the last response repeats.

    A response is a string (stdout), a CompletedProcess, an exception to raise, or a callable
    taking the args and returning one of those.
    """

    def __init__(self, script):
        self.script = {key: list(value) if isinstance(value, list) else [value] for key, value in script.items()}
        self.calls = []
        self.timeouts = []
        self.on_call = None

    @staticmethod
    def key(args):
        if args[:1] in (["pair"], ["connect"]):
            return args[0]
        return " ".join(args)

    def __call__(self, args, serial=None, timeout=120):
        self.calls.append(list(args))
        self.timeouts.append(timeout)
        if self.on_call:
            self.on_call(list(args), timeout)
        queue = self.script.get(self.key(args))
        if not queue:
            return proc("")
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if callable(item) and not isinstance(item, BaseException):
            item = item(args)
        if isinstance(item, BaseException):
            raise item
        return item if isinstance(item, subprocess.CompletedProcess) else proc(item)

    def called(self, first):
        return [call for call in self.calls if call[:1] == [first]]


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def parse_events(text):
    return [json.loads(line) for line in text.splitlines()]


class FlowTest(unittest.TestCase):
    def run_flow(self, method, script, json_mode=True, listing=None, secret=None, **kwargs):
        """Run run_connect against a FakeAdb. Returns (exit code, events, fake, raw output)."""
        fake = script if isinstance(script, FakeAdb) else FakeAdb(script)
        clock = Clock()
        out = io.StringIO()
        options = dict(
            reporter=connect.Reporter(json_mode, stream=out), lang="en", timeout=30, interactive=False,
            stdin=io.StringIO(""), clock=clock, sleep=clock.sleep, system="Windows", browser=lambda url: True,
        )
        options.update(kwargs)
        listing = listing or mock.Mock(side_effect=AssertionError("OS diagnosis must not run"))
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(adb, "ADB", "adb"))
            stack.enter_context(mock.patch.object(adb, "adb_run", fake))
            stack.enter_context(mock.patch.object(connect, "_os_usb_listing", listing))
            if secret:
                stack.enter_context(mock.patch.object(connect.qr, "new_pairing_secret", lambda: secret))
            code = connect.run_connect(method, **options)
        text = out.getvalue()
        return code, (parse_events(text) if json_mode else []), fake, text

    @staticmethod
    def codes(events):
        return [event["event"] for event in events]

    def test_adb_missing(self):
        out = io.StringIO()
        with mock.patch.object(adb, "ADB", None):
            code = connect.run_connect("qr", reporter=connect.Reporter(True, stream=out), lang="en",
                                       system="Windows", interactive=False, stdin=io.StringIO(""))
        events = parse_events(out.getvalue())
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["adb_missing"])
        self.assertEqual(events[0]["install"], connect_text.install_hint("Windows"))
        self.assertEqual(events[0]["install"], "winget install --id Google.PlatformTools -e "
                         "--accept-source-agreements --accept-package-agreements")
        self.assertEqual(events[0]["message"], connect_text.MESSAGES["adb_missing"][0])
        self.assertEqual(events[0]["next"], connect_text.MESSAGES["adb_missing"][1])

    def test_adb_too_old_blocks_qr_not_usb(self):
        for method in ("qr", "code"):
            code, events, fake, _ = self.run_flow(method, {"version": VERSION_OLD, "devices -l": HEADER})
            self.assertEqual(code, 2)
            self.assertEqual(self.codes(events), ["adb_too_old"])
            self.assertEqual(events[0]["install"], connect_text.install_hint("Windows"))
            self.assertFalse(fake.called("mdns"))
        code, events, _, _ = self.run_flow("usb", {"version": VERSION_OLD, "devices -l": [HEADER, HEADER + USB_ROW]})
        self.assertEqual(code, 0)
        self.assertEqual(self.codes(events), ["usb_waiting", "connected"])

    def test_already_connected_any_method(self):
        for method in ("auto", "qr", "usb", "code"):
            code, events, fake, _ = self.run_flow(method, {"version": VERSION_OK, "devices -l": HEADER + USB_ROW})
            self.assertEqual(code, 0, method)
            self.assertEqual(self.codes(events), ["connected"])
            self.assertEqual(events[0]["serial"], "ABC123")
            self.assertEqual(events[0]["transport"], "usb")
            self.assertEqual(events[0]["model"], "SM_S918B")
            self.assertFalse(fake.called("mdns"))

    def test_wifi_twin_is_one_phone(self):
        script = {"version": VERSION_OK, "devices -l": HEADER + WIFI_IP_ROW + WIFI_MDNS_ROW}
        code, events, _, _ = self.run_flow("qr", script)
        self.assertEqual(code, 0)
        self.assertEqual(self.codes(events), ["connected"])
        self.assertEqual((events[0]["serial"], events[0]["transport"]), ("192.168.1.42:37099", "wifi"))

    def test_multiple_devices(self):
        script = {"version": VERSION_OK, "devices -l": HEADER + USB_ROW + WIFI_IP_ROW}
        code, events, _, _ = self.run_flow("usb", script)
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["multiple_devices"])
        self.assertEqual(events[0]["devices"], [
            {"serial": "ABC123", "model": "SM_S918B", "transport": "usb"},
            {"serial": "192.168.1.42:37099", "model": "Pixel_8", "transport": "wifi"},
        ])
        code, events, _, _ = self.run_flow("usb", script, serial="192.168.1.42:37099")
        self.assertEqual(code, 0)
        self.assertEqual(self.codes(events), ["connected"])
        self.assertEqual(events[0]["model"], "Pixel_8")
        code, _, _, text = self.run_flow("usb", script, json_mode=False)
        self.assertEqual(code, 2)
        self.assertIn("1. SM_S918B (usb, ABC123)", text)
        self.assertIn("2. Pixel_8 (wifi, 192.168.1.42:37099)", text)

    def test_auto_non_interactive_asks_method(self):
        stdin = mock.Mock()
        stdin.isatty.return_value = False
        code, events, fake, _ = self.run_flow("auto", {"version": VERSION_OK, "devices -l": HEADER},
                                              interactive=None, stdin=stdin)
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["choose_method"])
        stdin.readline.assert_not_called()
        stdin.read.assert_not_called()
        self.assertFalse(fake.called("mdns"))

    def test_auto_interactive_picks_usb(self):
        script = {"version": VERSION_OK, "devices -l": [HEADER, HEADER + USB_ROW]}
        code, _, fake, text = self.run_flow("auto", script, json_mode=False, interactive=True,
                                            stdin=io.StringIO("u\n"))
        self.assertEqual(code, 0)
        self.assertIn("Wi-Fi QR (Android 11+) or cable? [q/u]", text)
        self.assertFalse(fake.called("mdns"))

    def qr_fake(self, name, connect_entry=True, extra=""):
        """devices empty until `adb connect`; services: empty, then this run's pairing entry, then
        (after pairing) the connect entry."""
        state = {"paired": False, "connected": False, "polls": 0}

        def services(args):
            state["polls"] += 1
            text = SERVICES + extra
            if state["paired"]:
                if connect_entry:
                    text += "adb-XYZ-1a2b3c\t_adb-tls-connect._tcp.\t192.168.1.42:37099\n"
            elif state["polls"] >= 2:
                text += f"{name}\t_adb-tls-pairing._tcp.\t192.168.1.42:37123\n"
            return text

        def pair(args):
            state["paired"] = True
            return "Successfully paired to 192.168.1.42:37123 [guid=adb-XYZ-1a2b3c]\n"

        def do_connect(args):
            state["connected"] = True
            return "connected to 192.168.1.42:37099\n"

        def devices(args):
            return HEADER + (WIFI_IP_ROW if state["connected"] else "")

        return FakeAdb({"version": VERSION_OK, "devices -l": devices, "mdns check": MDNS_OK,
                        "mdns services": services, "pair": pair, "connect": do_connect})

    SECRET = ("cyp-Ab3dEf7h", "Zq8Wx2Lm9K")

    def run_qr(self, json_mode=True, connect_entry=True, **kwargs):
        return self.run_flow("qr", self.qr_fake(self.SECRET[0], connect_entry), json_mode=json_mode,
                             secret=self.SECRET, **kwargs)

    def test_qr_happy_path(self):
        code, events, fake, _ = self.run_qr()
        self.assertEqual(code, 0)
        self.assertEqual(self.codes(events), ["qr", "waiting_scan", "paired", "connected"])
        name, password = self.SECRET
        self.assertEqual(events[0]["payload"], f"WIFI:T:ADB;S:{name};P:{password};;")
        self.assertEqual(events[0]["modules"], connect.qr.qr_modules(events[0]["payload"]))
        self.assertEqual(fake.called("pair"), [["pair", "192.168.1.42:37123", password]])
        self.assertEqual(fake.called("connect"), [["connect", "192.168.1.42:37099"]])
        self.assertEqual((events[-1]["transport"], events[-1]["model"]), ("wifi", "Pixel_8"))

    def test_qr_ignores_foreign_pairing_service(self):
        foreign = "cyp-other123\t_adb-tls-pairing._tcp.\t192.168.1.50:40000\n"
        fake = FakeAdb({"version": VERSION_OK, "devices -l": HEADER, "mdns check": MDNS_OK,
                        "mdns services": SERVICES + foreign})
        code, events, fake, _ = self.run_flow("qr", fake, secret=self.SECRET, timeout=10)
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["qr", "waiting_scan", "timeout"])
        self.assertEqual(fake.called("pair"), [])

    def test_qr_secret_only_in_qr_event(self):
        password = self.SECRET[1]
        code, events, _, text = self.run_qr()
        self.assertEqual(code, 0)
        self.assertEqual(text.count(password), 1)
        for event in events:
            if event["event"] == "qr":
                self.assertIn(password, event["payload"])
                rest = {key: value for key, value in event.items() if key not in ("payload", "modules")}
                self.assertNotIn(password, json.dumps(rest))
            else:
                self.assertNotIn(password, json.dumps(event))
        code, _, _, text = self.run_qr(json_mode=False)
        self.assertEqual(code, 0)
        self.assertNotIn(password, text)
        self.assertNotIn("WIFI:T:ADB", text)

    def capture_pages(self):
        written = []
        real_write = connect.write_page

        def write_page(svg, lang):
            written.append(real_write(svg, lang))
            return written[-1]

        return written, mock.patch.object(connect, "write_page", write_page)

    def test_qr_browser_unavailable_prints_path(self):
        written, patch = self.capture_pages()
        with patch:
            code, _, _, text = self.run_qr(json_mode=False, browser=lambda url: False)
        self.assertEqual(code, 0)
        self.assertIn("Open this file in your browser: " + str(written[0]), text)
        self.assertFalse(written[0].exists())

    def test_qr_opens_page_in_browser(self):
        opened = []
        written, patch = self.capture_pages()
        with patch:
            code, events, _, _ = self.run_qr(browser=lambda url: opened.append(url) or True)
        self.assertEqual(code, 0)
        self.assertEqual(opened, [written[0].as_uri()])
        self.assertEqual(events[0]["page"], str(written[0]))

    def test_json_mode_writes_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(tempfile, "tempdir", tmp):
                code, events, _, _ = self.run_qr(write_file=False, open_browser=False,
                                                 browser=mock.Mock(side_effect=AssertionError("no browser")))
            self.assertEqual(code, 0)
            self.assertIsNone(events[0]["page"])
            self.assertEqual(list(Path(tmp).glob("cyp-connect-*")), [])

    def test_mdns_failure(self):
        for check in (adb.AdbError("adb timed out after 10s: adb mdns check"),
                      proc("ERROR: mdns daemon unavailable\n", returncode=1)):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code, events, fake, _ = self.run_flow(
                    "qr", {"version": VERSION_OK, "devices -l": HEADER, "mdns check": check})
            self.assertEqual(code, 2)
            self.assertEqual(self.codes(events), ["mdns_unavailable"])
            self.assertEqual(err.getvalue(), "")
            self.assertFalse(fake.called("pair"))

    def test_page_deleted_on_interrupt(self):
        def interrupt(seconds):
            raise KeyboardInterrupt

        written, patch = self.capture_pages()
        with patch:
            code, events, _, _ = self.run_qr(sleep=interrupt)
            self.assertEqual(code, 130)
            self.assertEqual(self.codes(events)[-1], "interrupted")
            self.assertTrue(events[0]["page"])
            code, _, _, _ = self.run_qr()
            self.assertEqual(code, 0)
            code, events, _, _ = self.run_qr(timeout=1)
            self.assertEqual(code, 2)
            self.assertEqual(self.codes(events)[-1], "timeout")
        self.assertEqual(len(written), 3)
        for path in written:
            self.assertTrue(path.parent.name.startswith("cyp-connect-"))
            self.assertFalse(path.exists())
            self.assertFalse(path.parent.exists())

    def test_qr_paired_but_no_connection(self):
        code, events, _, _ = self.run_qr(connect_entry=False)
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["qr", "waiting_scan", "paired", "connect_failed"])

    def test_qr_pair_failed(self):
        fake = self.qr_fake(self.SECRET[0])
        fake.script["pair"] = [proc("Failed: Unable to start pairing client.\n", returncode=1)]
        code, events, _, _ = self.run_flow("qr", fake, secret=self.SECRET)
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events)[-1], "pair_failed")

    def test_qr_pair_timeout_hides_password(self):
        password = self.SECRET[1]
        for json_mode in (True, False):
            fake = self.qr_fake(self.SECRET[0])
            fake.script["pair"] = [adb.AdbError("adb timed out after 30s: adb pair 192.168.1.42:37123 " + password)]
            code, events, _, text = self.run_flow("qr", fake, json_mode=json_mode, secret=self.SECRET)
            self.assertEqual(code, 2)
            if json_mode:
                self.assertEqual(self.codes(events)[-1], "pair_failed")
                later = [json.dumps(event) for event in events if event["event"] != "qr"]
                self.assertNotIn(password, "\n".join(later))
            else:
                self.assertNotIn(password, text)
                self.assertIn(connect_text.MESSAGES["pair_failed"][0], text)

    def hanging_run(self, method, script, hang, timeout=10, **kwargs):
        """Run a flow where the commands in `hang` use up their whole timeout, then fail.

        Returns (exit code, events, [(call, timeout, remaining)] after the deadline was set, run)."""
        runs = []

        class SpyRun(connect._Run):
            def __init__(self, **options):
                super().__init__(**options)
                runs.append(self)

        fake = FakeAdb(script)
        seen = []

        def on_call(args, call_timeout):
            run = runs[0]
            if run.deadline:
                seen.append((args, call_timeout, run.deadline - run.clock()))
            if fake.key(args) in hang:
                run.sleep(call_timeout)
                fake.script[fake.key(args)] = [adb.AdbError(f"adb timed out after {call_timeout}s")]

        fake.on_call = on_call
        with mock.patch.object(connect, "_Run", SpyRun):
            code, events, _, _ = self.run_flow(method, fake, timeout=timeout, **kwargs)
        return code, events, seen, runs[0]

    def test_calls_never_outlive_the_deadline(self):
        qr_script = {"version": VERSION_OK, "devices -l": HEADER, "mdns check": MDNS_OK, "mdns services": SERVICES}
        cases = (
            ("qr", qr_script, {"mdns services"}),
            ("qr", qr_script, {"mdns check"}),
            ("usb", {"version": VERSION_OK, "devices -l": HEADER}, {"devices -l"}),
        )
        for method, script, hang in cases:
            with self.subTest(method=method, hang=hang):
                listing = mock.Mock(return_value="[]")
                code, _, seen, run = self.hanging_run(method, dict(script), hang, listing=listing,
                                                      secret=self.SECRET)
                self.assertEqual(code, 2)
                self.assertTrue(seen)
                for args, call_timeout, remaining in seen:
                    self.assertLessEqual(call_timeout, max(1, remaining), args)
                self.assertLessEqual(run.clock(), run.deadline + 1 + connect.POLL_SECONDS)

    def test_devices_call_is_short(self):
        fake = FakeAdb({"version": VERSION_OK, "devices -l": [HEADER, HEADER + USB_ROW]})
        code, _, _, _ = self.run_flow("usb", fake)
        self.assertEqual(code, 0)
        device_timeouts = [t for call, t in zip(fake.calls, fake.timeouts) if call == ["devices", "-l"]]
        self.assertEqual(len(device_timeouts), 2)
        self.assertTrue(all(t <= 10 for t in device_timeouts), device_timeouts)

    def test_usb_ignores_stale_wifi_rows(self):
        stale = HEADER + "192.168.1.42:37099 offline\n" + "adb-XYZ-1a2b3c._adb-tls-connect._tcp offline\n"
        listing = mock.Mock(return_value=WPD_SAMPLE)
        code, events, fake, _ = self.run_flow("usb", {"version": VERSION_OK, "devices -l": stale},
                                              listing=listing, timeout=20)
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["usb_waiting", "usb_debugging_off", "timeout"])
        self.assertFalse(fake.called("kill-server"))
        listing.assert_called_once_with("Windows")
        mixed = HEADER + "192.168.1.42:37099 offline\n" + "ABC123 unauthorized usb:1-1 transport_id:1\n"
        code, events, fake, _ = self.run_flow("usb", {"version": VERSION_OK, "devices -l": mixed})
        self.assertEqual(self.codes(events), ["usb_waiting", "usb_unauthorized", "timeout"])
        self.assertFalse(fake.called("kill-server"))

    def test_usb_sequence(self):
        unauthorized = HEADER + "ABC123 unauthorized usb:1-1 transport_id:1\n"
        script = {"version": VERSION_OK, "devices -l": [HEADER, unauthorized, unauthorized, HEADER + USB_ROW]}
        code, events, _, _ = self.run_flow("usb", script)
        self.assertEqual(code, 0)
        self.assertEqual(self.codes(events), ["usb_waiting", "usb_unauthorized", "connected"])
        self.assertEqual(events[-1]["model"], "SM_S918B")

    def test_usb_offline_restarts_server_once(self):
        offline = HEADER + "ABC123 offline usb:1-1 transport_id:1\n"
        code, events, fake, _ = self.run_flow("usb", {"version": VERSION_OK, "devices -l": [HEADER, offline]})
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["usb_waiting", "usb_offline", "timeout"])
        self.assertEqual(fake.called("kill-server"), [["kill-server"]])
        self.assertEqual(fake.called("start-server"), [["start-server"]])

    def test_usb_nothing_runs_os_diagnosis_once(self):
        listing = mock.Mock(return_value=WPD_SAMPLE)
        code, events, _, _ = self.run_flow("usb", {"version": VERSION_OK, "devices -l": HEADER},
                                           listing=listing, timeout=20)
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["usb_waiting", "usb_debugging_off", "timeout"])
        listing.assert_called_once_with("Windows")

    def test_usb_timeout_does_not_suggest_a_cable(self):
        code, events, _, _ = self.run_flow("usb", {"version": VERSION_OK, "devices -l": HEADER},
                                           listing=mock.Mock(return_value=WPD_SAMPLE), timeout=20)
        self.assertEqual(code, 2)
        last = events[-1]
        self.assertEqual(last["event"], "timeout")
        self.assertEqual(last["method"], "usb")
        self.assertEqual(last["next"], connect_text.USB_TIMEOUT_NEXT)
        self.assertNotIn("USB cable", last["next"])

    def test_qr_timeout_still_offers_the_cable(self):
        code, events, _, _ = self.run_flow("qr", {"version": VERSION_OK, "devices -l": HEADER,
                                                  "mdns check": "mdns daemon version", "mdns services": ""},
                                           timeout=20)
        self.assertEqual(events[-1]["event"], "timeout")
        self.assertIn("USB cable", events[-1]["next"])

    def test_usb_diagnosis_per_os(self):
        for system, text, expected in (
            ("Darwin", "Pixel:\n  Vendor ID: 0x18d1  (Google Inc.)\n", "usb_debugging_off"),
            ("Linux", "1d6b\n2717\n", "usb_debugging_off"),
            ("Linux", "1d6b\n", "usb_not_seen"),
            ("Windows", "", "usb_not_seen"),
        ):
            with mock.patch.object(connect, "_os_usb_listing", return_value=text):
                self.assertEqual(connect._diagnose_usb(system), expected, system)

    def code_script(self, pair_ok=True):
        return {
            "version": VERSION_OK,
            "devices -l": [HEADER, HEADER, HEADER + WIFI_IP_ROW],
            "mdns check": MDNS_OK,
            "mdns services": SERVICES
            + "adb-XYZ-1a2b3c\t_adb-tls-pairing._tcp.\t192.168.1.42:41000\n"
            + "adb-XYZ-1a2b3c\t_adb-tls-connect._tcp.\t192.168.1.42:37099\n",
            "pair": "Successfully paired to 192.168.1.42:41000\n" if pair_ok else proc("Failed: Wrong password\n", 1),
            "connect": "connected to 192.168.1.42:37099\n",
        }

    def test_code_from_pipe(self):
        for json_mode in (True, False):
            code, events, fake, text = self.run_flow("code", self.code_script(), json_mode=json_mode,
                                                     stdin=io.StringIO("123456\n"))
            self.assertEqual(code, 0)
            self.assertEqual(fake.called("pair"), [["pair", "192.168.1.42:41000", "123456"]])
            self.assertNotIn("123456", text)
            if json_mode:
                self.assertEqual(self.codes(events), ["code_waiting", "paired", "connected"])
        code, events, fake, _ = self.run_flow("code", self.code_script(), stdin=io.StringIO("12a456\n"))
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events), ["code_waiting", "code_invalid"])
        self.assertEqual(fake.called("pair"), [])
        code, events, _, _ = self.run_flow("code", self.code_script(pair_ok=False), stdin=io.StringIO("123456\n"))
        self.assertEqual(code, 2)
        self.assertEqual(self.codes(events)[-1], "pair_failed")

    def test_code_interactive_uses_getpass(self):
        with mock.patch.object(connect.getpass, "getpass", return_value="654321") as ask:
            code, _, fake, _ = self.run_flow("code", self.code_script(), interactive=True,
                                             stdin=io.StringIO("should not be read\n"))
        self.assertEqual(code, 0)
        ask.assert_called_once()
        self.assertEqual(fake.called("pair"), [["pair", "192.168.1.42:41000", "654321"]])

    def test_reporter(self):
        out = io.StringIO()
        connect.Reporter(False, stream=out).emit("usb_unauthorized")
        message, nxt = connect_text.MESSAGES["usb_unauthorized"]
        self.assertEqual(out.getvalue(), f"{message}\nNext: {nxt}\n")
        out = io.StringIO()
        connect.Reporter(False, stream=out).emit("waiting_scan")
        self.assertEqual(out.getvalue(), connect_text.MESSAGES["waiting_scan"][0] + "\n")
        out = io.StringIO()
        connect.Reporter(True, stream=out).emit("connected", serial="A", transport="usb", model="M")
        self.assertEqual(json.loads(out.getvalue()), {
            "event": "connected", "message": connect_text.MESSAGES["connected"][0], "next": "",
            "serial": "A", "transport": "usb", "model": "M",
        })
        self.assertEqual(out.getvalue().count("\n"), 1)

    def test_render_page(self):
        svg = connect.qr.qr_svg(connect.qr.qr_modules("WIFI:T:ADB;S:cyp-abcdefgh;P:abcdefghij;;"))
        page = connect.render_page(svg, "es")
        self.assertIn(connect_text.PAGE_TEXT["es"]["title"], page)
        self.assertIn(svg, page)
        for note in connect_text.BRAND_NOTES["es"].values():
            self.assertIn(note, page)
        self.assertNotIn("<script", page.lower())
        self.assertIsNone(re.search(r"(src|href)\s*=\s*[\"']?\s*(https?:)?//", page, re.IGNORECASE))
        self.assertNotIn("@import", page)
        self.assertIn('<html lang="es">', page)
        self.assertIn("<details", page)
        self.assertIn(connect_text.PAGE_TEXT["es"]["usb_title"], page)
        self.assertIn(connect_text.PAGE_TEXT["en"]["title"], connect.render_page(svg, "en"))

    def test_write_page(self):
        path = connect.write_page("<svg></svg>", "en")
        try:
            self.assertEqual(path.name, "connect.html")
            self.assertTrue(path.parent.name.startswith("cyp-connect-"))
            self.assertIn("<svg></svg>", path.read_text(encoding="utf-8"))
        finally:
            path.unlink()
            path.parent.rmdir()


class CommandTest(unittest.TestCase):
    def test_connect_parser(self):
        parser = phone.build_parser()
        args = parser.parse_args(["connect", "--qr", "--json"])
        self.assertTrue(args.qr and args.json)
        args = parser.parse_args(["--json", "connect", "--usb"])
        self.assertTrue(args.usb and args.json)
        args = parser.parse_args(["connect"])
        self.assertFalse(args.json or args.qr or args.usb or args.code or args.no_browser)
        self.assertEqual(args.timeout, 90)
        args = parser.parse_args(["connect", "--code", "--no-browser", "--lang", "es", "--timeout", "120"])
        self.assertEqual((args.code, args.no_browser, args.lang, args.timeout), (True, True, "es", 120))
        for bad in (["connect", "--qr", "--usb"], ["connect", "--lang", "fr"], ["connect", "--timeout", "0"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser.parse_args(bad)

    def test_cmd_connect_maps_args(self):
        with mock.patch.object(phone.connect, "run_connect", return_value=0) as run:
            self.assertEqual(phone.main(["connect", "--qr", "--json"]), 0)
        method, kwargs = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(method, "qr")
        self.assertFalse(kwargs["write_file"])
        self.assertFalse(kwargs["open_browser"])
        self.assertTrue(kwargs["reporter"].json_mode)
        with mock.patch.object(phone.connect, "run_connect", return_value=2) as run:
            self.assertEqual(phone.main(["connect", "--no-browser", "--lang", "es"]), 2)
        method, kwargs = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual((method, kwargs["lang"], kwargs["write_file"], kwargs["open_browser"]),
                         ("auto", "es", True, False))
        self.assertFalse(kwargs["reporter"].json_mode)

    def test_cmd_connect_uses_android_serial(self):
        with mock.patch.dict(os.environ, {"ANDROID_SERIAL": "ENV123"}), \
                mock.patch.object(phone.connect, "run_connect", return_value=0) as run:
            phone.main(["connect", "--usb"])
            self.assertEqual(run.call_args.kwargs["serial"], "ENV123")
            phone.main(["--serial", "CLI456", "connect", "--usb"])
            self.assertEqual(run.call_args.kwargs["serial"], "CLI456")
        env = {k: v for k, v in os.environ.items() if k != "ANDROID_SERIAL"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(phone.connect, "run_connect", return_value=0) as run:
            phone.main(["connect", "--usb"])
            self.assertIsNone(run.call_args.kwargs["serial"])

    def test_doctor_points_to_connect(self):
        fake = FakeAdb({"version": VERSION_OK, "devices -l": HEADER})
        out = io.StringIO()
        with mock.patch.object(adb, "ADB", "adb"), mock.patch.object(adb, "adb_run", fake), \
                contextlib.redirect_stdout(out):
            self.assertEqual(phone.main(["doctor"]), 2)
        self.assertIn("Run: cleanyourphone connect --qr (Android 11+) or cleanyourphone connect --usb",
                      out.getvalue())
        self.assertNotIn("Connect the phone by USB", out.getvalue())

    def test_version(self):
        self.assertEqual(phone.VERSION, "0.5.0")


if __name__ == "__main__":
    unittest.main()
