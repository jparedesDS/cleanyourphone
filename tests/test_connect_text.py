import locale
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import connect_text as ct  # noqa: E402

CODES = {
    "adb_missing", "adb_too_old", "multiple_devices", "choose_method", "connected", "qr",
    "waiting_scan", "paired", "mdns_unavailable", "pair_failed", "connect_failed", "usb_waiting",
    "usb_unauthorized", "usb_offline", "usb_no_permission", "usb_debugging_off",
    "usb_driver_missing", "usb_not_seen", "code_waiting", "code_invalid", "timeout",
    "interrupted",
}


class ConnectTextTests(unittest.TestCase):
    def test_every_code_has_text(self):
        self.assertEqual(set(ct.MESSAGES), CODES)
        for code, (msg, nxt) in ct.MESSAGES.items():
            self.assertTrue(msg.strip(), code)
            self.assertTrue(msg.isascii() and nxt.isascii(), code)
            if code not in ("connected", "paired", "waiting_scan", "qr", "usb_waiting",
                            "code_waiting", "interrupted"):
                self.assertTrue(nxt.strip(), code)

    def test_page_text_parity(self):
        self.assertEqual(ct.PAGE_TEXT["en"].keys(), ct.PAGE_TEXT["es"].keys())
        self.assertEqual(set(ct.BRAND_NOTES["en"]), set(ct.BRAND_NOTES["es"]))
        self.assertEqual(set(ct.BRAND_NOTES["en"]),
                         {"samsung", "xiaomi", "oneplus_oppo_realme", "motorola", "pixel"})
        for table in (ct.PAGE_TEXT, ct.BRAND_NOTES):
            for lang in table.values():
                for k, v in lang.items():
                    self.assertTrue(v.strip(), k)
        for k in ("title", "intro", "step_dev_options", "step_wireless", "step_scan",
                  "after_scan", "usb_title", "usb_steps", "brand_title"):
            self.assertIn(k, ct.PAGE_TEXT["en"])

    def test_no_ports_on_main_path(self):
        pat = re.compile(r"\bIP\b|(?i:\bport\b|\bpuerto\b)")
        for lang, d in ct.PAGE_TEXT.items():
            for k, v in d.items():
                if k.startswith("step_"):
                    self.assertIsNone(pat.search(v), (lang, k))

    def test_pick_lang(self):
        self.assertEqual(ct.pick_lang("es"), "es")
        self.assertEqual(ct.pick_lang("en"), "en")
        with mock.patch.object(locale, "getlocale", return_value=("es_ES", "UTF-8")):
            self.assertEqual(ct.pick_lang("fr"), "es")
            self.assertEqual(ct.pick_lang(None), "es")
        with mock.patch.object(locale, "getlocale", return_value=("de_DE", "UTF-8")):
            self.assertEqual(ct.pick_lang("fr"), "en")
        for name in ("Spanish_Spain", "spanish_Mexico", "SPANISH"):
            with mock.patch.object(locale, "getlocale", return_value=(name, "1252")):
                self.assertEqual(ct.pick_lang(None), "es", name)

    def test_pick_lang_without_locale_reads_lang(self):
        with mock.patch.object(locale, "getlocale", return_value=(None, None)):
            with mock.patch.dict(ct.os.environ, {"LANG": "es_MX.UTF-8"}):
                self.assertEqual(ct.pick_lang(None), "es")
            env = {k: v for k, v in ct.os.environ.items() if k != "LANG"}
            with mock.patch.dict(ct.os.environ, env, clear=True):
                self.assertEqual(ct.pick_lang(None), "en")

    def test_install_hint(self):
        self.assertEqual(
            ct.install_hint("Windows"),
            "winget install --id Google.PlatformTools -e --accept-source-agreements --accept-package-agreements",
        )
        self.assertEqual(ct.install_hint("Darwin"), "brew install --cask android-platform-tools")
        self.assertIn("31.0.0", ct.install_hint("Linux"))


if __name__ == "__main__":
    unittest.main()
