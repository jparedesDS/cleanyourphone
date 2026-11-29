import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DocsTest(unittest.TestCase):
    def test_public_install_uses_pypi(self):
        for name in ("README.md", "README.es.md", "docs/CLI.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(document=name):
                self.assertIn("pipx install cleanyourphone", text)
                self.assertIsNone(
                    re.search(
                        r"pipx install git\+https://github\.com/jparedesDS/cleanyourphone(?:\.git)?",
                        text,
                    )
                )

    def test_connect_guide_leads_with_qr(self):
        text = (ROOT / "docs" / "CONNECT.md").read_text(encoding="utf-8")
        self.assertIn("connect --qr", text)
        self.assertIn("adb pair", text)
        self.assertLess(text.index("connect --qr"), text.index("adb pair"))

    def test_prompts_point_to_skill(self):
        for name in ("PROMPT.md", "PROMPT.es.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(document=name):
                self.assertIn("SKILL.md", text)
                self.assertNotIn("Build number", text)
                self.assertNotIn("Número de compilación", text)
                self.assertNotIn("First response", text)
                self.assertNotIn("First response", text.replace("Primera respuesta", ""))

    def test_changelog_has_040(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## 0.4.0", text)
        self.assertIn("Android 8", text)

    def test_serial_is_documented_as_a_global_option(self):
        for name in ("docs/CONNECT.md", "docs/TROUBLESHOOTING.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(document=name):
                self.assertNotIn("pass `--serial <serial>`", text)
                self.assertIn("--serial <serial> ", text)

    def test_readmes_do_not_say_skill_contains_adb_commands(self):
        for name in ("README.md", "README.es.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(document=name):
                self.assertIn("references/manual-adb.md", text)

    def test_packages_ship_third_party_notices(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r"^license-files\s*=\s*\[(.*?)\]", text, re.M)
        self.assertIsNotNone(match)
        files = re.findall(r'"([^"]+)"', match.group(1))
        self.assertEqual(files, ["LICENSE", "THIRD_PARTY_NOTICES.md"])
        self.assertTrue((ROOT / "THIRD_PARTY_NOTICES.md").is_file())

    def test_prompts_name_a_connect_method(self):
        for name in ("PROMPT.md", "PROMPT.es.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(document=name):
                self.assertIsNone(re.search(r"cleanyourphone connect(?! --(?:qr|usb|code))", text))
                self.assertIn("connect --qr", text)
                self.assertIn("connect --usb", text)
