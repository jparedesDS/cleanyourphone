import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import qr  # noqa: E402

PAYLOAD = "WIFI:T:ADB;S:cyp-abcd1234;P:Pw12345678;;"


class QrTests(unittest.TestCase):
    def test_secret_shape(self):
        names = set()
        for _ in range(50):
            name, password = qr.new_pairing_secret()
            self.assertRegex(name, r"^cyp-[A-Za-z0-9]{8}$")
            self.assertRegex(password, r"^[A-Za-z0-9]{10}$")
            names.add(name)
        self.assertEqual(len(names), 50)

    def test_payload_format(self):
        self.assertEqual(qr.adb_pairing_payload("cyp-abcd1234", "Pw12345678"), PAYLOAD)
        for bad in (";", ":", "\\", ",", '"'):
            with self.assertRaises(ValueError):
                qr.adb_pairing_payload("cyp-ab" + bad, "Pw12345678")
            with self.assertRaises(ValueError):
                qr.adb_pairing_payload("cyp-abcd1234", "Pw" + bad)
        with self.assertRaises(ValueError):
            qr.adb_pairing_payload("", "Pw12345678")
        with self.assertRaises(ValueError):
            qr.adb_pairing_payload("cyp-abcd1234", "")

    def test_modules_structure(self):
        m = qr.qr_modules(PAYLOAD)
        size = len(m)
        self.assertTrue(any(size == 4 * v + 17 for v in range(1, 11)))
        for row in m:
            self.assertEqual(len(row), size)
            self.assertTrue(all(c in (0, 1) for c in row))
        for oy, ox in ((0, 0), (0, size - 7), (size - 7, 0)):
            for y in range(7):
                for x in range(7):
                    ring = max(abs(x - 3), abs(y - 3))
                    expected = 0 if ring == 2 else 1
                    self.assertEqual(m[oy + y][ox + x], expected, (oy, ox, y, x))

    def test_modules_deterministic(self):
        self.assertEqual(qr.qr_modules(PAYLOAD), qr.qr_modules(PAYLOAD))

    def test_svg(self):
        m = qr.qr_modules(PAYLOAD)
        size = len(m)
        svg = qr.qr_svg(m)
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn(f'viewBox="0 0 {size + 8} {size + 8}"', svg)
        self.assertIn('width="%d"' % ((size + 8) * 8), svg)
        self.assertIn('fill="#fff"', svg)
        self.assertEqual(len(re.findall(r"<path", svg)), 1)
        self.assertNotIn("<script", svg)


if __name__ == "__main__":
    unittest.main()
