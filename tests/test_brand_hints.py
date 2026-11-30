import contextlib
import io
import json
import subprocess
import unittest
from unittest import mock

from tools import adb, brand_text, connect, phone, silence


def proc(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess(["adb"], returncode, stdout, stderr)


class BrandHintsTest(unittest.TestCase):
    def test_xiaomi_prop_zero_gives_hint(self):
        hints = brand_text.brand_hints({"brand": "Redmi"}, {"persist.security.adbinput": "0"})
        self.assertEqual([h["code"] for h in hints], ["xiaomi_security_settings"])
        self.assertEqual(set(hints[0]), {"code", "message", "next"})

    def test_xiaomi_prop_one_or_samsung_gives_none(self):
        self.assertEqual(brand_text.brand_hints({"brand": "xiaomi"}, {"persist.security.adbinput": "1"}), [])
        self.assertEqual(brand_text.brand_hints({"brand": "samsung"}, {"persist.security.adbinput": "0"}), [])

    def test_texts_in_both_languages(self):
        for code, langs in brand_text.HINTS.items():
            self.assertEqual(set(langs), {"en", "es"}, code)
        self.assertIn("Depuración USB (ajustes de seguridad)", brand_text.HINTS["xiaomi_security_settings"]["es"][1])
        self.assertIn("Desactivar la supervisión de permisos", brand_text.HINTS["oplus_permission_monitoring"]["es"][1])

    def test_refusal_hint_by_brand(self):
        self.assertIn("USB debugging (Security settings)", brand_text.refusal_hint("xiaomi"))
        self.assertIn("Disable permission monitoring", brand_text.refusal_hint("oplus"))
        self.assertIsNone(brand_text.refusal_hint("samsung"))

    def _refusal(self, brand):
        def fake_getprop(serial, key):
            return brand if key == "ro.product.brand" else ""
        with mock.patch.object(adb, "getprop", fake_getprop):
            return brand_text.refusal_hint_for("S", "java.lang.SecurityException: denied")

    def test_disable_refusal_includes_brand_hint(self):
        self.assertIn("USB debugging (Security settings)", self._refusal("Redmi"))
        self.assertIn("Disable permission monitoring", self._refusal("realme"))
        self.assertEqual(self._refusal("samsung"), "")
        self.assertEqual(brand_text.refusal_hint_for("S", "Error: other"), "")

    def test_disable_one_dies_with_hint(self):
        meta = {"enabled": ["com.x.app"], "disabled": []}
        out = proc("java.lang.SecurityException: Permission denied")
        with mock.patch.object(adb, "valid_package", return_value=True), \
                mock.patch.object(phone.protected, "reason", return_value=""), \
                mock.patch.object(adb, "package_set", return_value=set()), \
                mock.patch.object(phone, "role_block_reason", return_value=""), \
                mock.patch.object(adb, "adb_run", return_value=out), \
                mock.patch.object(adb, "getprop", lambda s, k: "OnePlus" if k == "ro.product.brand" else ""):
            with self.assertRaises(SystemExit) as caught:
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    phone.disable_one("S", "com.x.app", meta, {})
        self.assertIn("Disable permission monitoring", err.getvalue() + str(caught.exception))


class ConnectedEventTest(unittest.TestCase):
    def _done(self, result):
        out = io.StringIO()
        run = connect._Run(reporter=connect.Reporter(True, stream=out), clock=lambda: 0.0)
        run.deadline = 0.0
        with mock.patch.object(adb, "adb_run", side_effect=result if isinstance(result, BaseException) else None,
                               return_value=None if isinstance(result, BaseException) else result):
            code = run.done({"serial": "ABC", "state": "device", "model": "M"})
        return code, json.loads(out.getvalue())

    def test_connected_event_has_hints(self):
        code, event = self._done(proc("Redmi\nXiaomi\n0\n"))
        self.assertEqual(code, 0)
        self.assertEqual([h["code"] for h in event["hints"]], ["xiaomi_security_settings"])

    def test_no_hints_for_other_brand_or_failure(self):
        self.assertEqual(self._done(proc("samsung\nsamsung\n\n"))[1]["hints"], [])
        self.assertEqual(self._done(adb.AdbError("boom"))[1]["hints"], [])
        code, event = self._done(proc("", returncode=1))
        self.assertEqual((code, event["hints"]), (0, []))


if __name__ == "__main__":
    unittest.main()
