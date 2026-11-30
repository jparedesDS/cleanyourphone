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

    def test_changelog_and_version_are_050(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## 0.5.0 - Unreleased", text)
        section = text.split("## 0.5.0", 1)[1].split("\n## ", 1)[0]
        for needle in ("ads", "silence", "bisect", "recheck", "reapply", "export", "import"):
            with self.subTest(needle=needle):
                self.assertIn(needle, section)

    def test_changelog_and_version_are_060(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import phone

        self.assertEqual(phone.VERSION, "0.6.0")
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("cleanyourphone.phone.VERSION", pyproject)  # version comes from phone.VERSION
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## 0.6.0 - Unreleased", text)
        section = text.split("## 0.6.0", 1)[1].split("\n## ", 1)[0]
        for needle in ("common", "Android 6", "bisect restart", "unsure", "catalog", "OPPO", "different_phone"):
            with self.subTest(needle=needle):
                self.assertIn(needle, section)

    def test_wave_b_commands_are_documented(self):
        cli = (ROOT / "docs" / "CLI.md").read_text(encoding="utf-8")
        for needle in ("`common", "--all", "bisect restart", "unsure", "dropped", "different_phone",
                       "Android 6–7: not yet tested on a real phone"):
            with self.subTest(needle=needle):
                self.assertIn(needle, cli)

    def test_no_stale_android_8_floor(self):
        for name in ("README.md", "README.es.md", "PROMPT.md", "PROMPT.es.md", "docs/FAQ.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertNotIn("Android 8+", text)
                self.assertNotIn("Android 8 and newer", text)
                self.assertNotIn("Android 8 o superior", text)

    def test_wave_a_commands_are_documented(self):
        cli = (ROOT / "docs" / "CLI.md").read_text(encoding="utf-8")
        for needle in ("`ads", "`ads open", "--notifications", "`silence", "`unsilence", "bisect start",
                       "bisect fixed", "bisect still-broken", "bisect status", "bisect abort",
                       "`recheck", "`reapply", "`export", "`import", "reboot --wait"):
            with self.subTest(document="docs/CLI.md", needle=needle):
                self.assertIn(needle, cli)
        safety = (ROOT / "docs" / "SAFETY.md").read_text(encoding="utf-8")
        for needle in ("POST_NOTIFICATIONS", "pm grant", "alarm", "Android 13"):
            with self.subTest(document="docs/SAFETY.md", needle=needle):
                self.assertIn(needle, safety)
        for name in ("CLAUDE.md", "AGENTS.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for needle in ("tools/catalog.py", "tools/brand_text.py", "tools/silence.py",
                           "tools/bisect_search.py", "tools/upkeep.py", "`catalog/`", "ads.md",
                           "tools/reboot.py", "`reboot`", "tools/common.py", "`common`",
                           "common.md", "bisect restart"):
                with self.subTest(document=name, needle=needle):
                    self.assertIn(needle, text)

    def test_ads_doc_points_to_the_ads_command(self):
        head = (ROOT / "docs" / "ADS.md").read_text(encoding="utf-8").split(chr(10) + "## ", 1)[0]
        self.assertIn("cleanyourphone ads", head)
        self.assertIn("CLI.md", head)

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
