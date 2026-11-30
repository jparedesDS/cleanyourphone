"""Shape and safety checks for SKILL.md and its reference files."""
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "SKILL.md"
REFERENCES = ROOT / "references"
RAW_BASE = "https://raw.githubusercontent.com/jparedesDS/cleanyourphone/main/references/"
STEP_LABELS = ("**Say**", "**Run**", "**Done when**", "**If it fails**")


def skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


def frontmatter(text: str) -> dict:
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        return {}
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def step_sections(text: str) -> list:
    """Return [(number, body)] for every '## Step N of 7' heading, in file order."""
    parts = re.split(r"^(## Step (\d) of 7\b.*)$", text, flags=re.M)
    sections = []
    for index in range(1, len(parts), 3):
        body = parts[index + 2]
        body = re.split(r"^## ", body, maxsplit=1, flags=re.M)[0]
        sections.append((int(parts[index + 1]), body))
    return sections


class SkillTest(unittest.TestCase):
    def test_frontmatter(self):
        fields = frontmatter(skill_text())
        self.assertEqual(fields.get("name"), "cleanyourphone")
        description = fields.get("description", "")
        self.assertTrue(description.startswith("Use when"), description)
        self.assertLessEqual(len(description), 500)

    def test_length_budget(self):
        lines = skill_text().splitlines()
        self.assertLessEqual(len(lines), 250, f"SKILL.md has {len(lines)} lines")

    def test_seven_steps(self):
        sections = step_sections(skill_text())
        self.assertEqual([number for number, _ in sections], [1, 2, 3, 4, 5, 6, 7])
        for number, body in sections:
            for label in STEP_LABELS:
                with self.subTest(step=number, label=label):
                    self.assertIn(label, body)

    def test_reference_links_exist(self):
        text = skill_text()
        linked = set(re.findall(r"references/([A-Za-z0-9_-]+\.md)", text))
        self.assertTrue(linked, "SKILL.md links no reference file")
        for name in sorted(linked):
            with self.subTest(linked=name):
                self.assertTrue((REFERENCES / name).is_file(), name)
        on_disk = {path.name for path in REFERENCES.glob("*.md")}
        self.assertEqual(on_disk - linked, set(), "reference files not linked from SKILL.md")
        self.assertIn(RAW_BASE, text)

    def test_no_protected_copy(self):
        text = skill_text()
        for name in ("com.android.providers", "com.google.android.gsf", "com.android.se"):
            with self.subTest(package=name):
                self.assertNotIn(name, text)

    def test_rules_kept(self):
        text = skill_text()
        for needle in (
            "pm disable-user --user 0",
            "backup",
            "verify",
            "restore",
            "cleanyourphone protected",
            "at most 5",
            # The never-list must stay spelled out in Rule 1.
            "pm uninstall",
            "pm hide",
            "pm clear",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        finish = dict(step_sections(text)).get(7, "")
        self.assertIn("Wireless debugging", finish)

    def test_connect_guidance(self):
        text = skill_text()
        self.assertIn("connect --qr", text)
        self.assertIn("connect --usb", text)
        step2 = dict(step_sections(text)).get(2, "")
        run = step2.split("**Run**", 1)[-1].split("**Done when**", 1)[0]
        calls = re.findall(r"(?:cleanyourphone|cyp|phone\.py) connect\b[^\n`]*", run)
        self.assertTrue(calls, "Step 2 Run has no connect call")
        for call in calls:
            with self.subTest(call=call):
                self.assertRegex(call, r"--(qr|usb|code)\b")

    def test_stop_conditions(self):
        text = skill_text()
        self.assertIn("## Stop conditions", text)
        section = text.split("## Stop conditions", 1)[1].split("\n## ", 1)[0]
        for needle in ("TV", "box", "Device Owner", "more than one user", "SDK below 23", "SDK 23–25", "30%"):
            with self.subTest(needle=needle):
                self.assertIn(needle, section)

    def test_code_digits_never_in_argv(self):
        texts = {"SKILL.md": skill_text()}
        texts.update({path.name: path.read_text(encoding="utf-8") for path in REFERENCES.glob("*.md")})
        for name, text in texts.items():
            with self.subTest(file=name):
                # No `--code` followed by digits or a placeholder for them: the code goes on stdin.
                self.assertNotRegex(text, r"--code[ =]+(?:\d|<)")
        self.assertIn("echo <digits> | cleanyourphone connect --code", texts["SKILL.md"])
        self.assertIn("| cleanyourphone connect --code", texts["connect.md"])

    def test_page_path_is_relayed_before_exit(self):
        """The QR page is deleted when `connect` exits; agents often see output only then."""
        texts = {"SKILL.md": skill_text(), "connect.md": (REFERENCES / "connect.md").read_text(encoding="utf-8")}
        for name, text in texts.items():
            flat = " ".join(text.split())
            with self.subTest(file=name):
                self.assertIn('"Open this file in your browser", the page could not open by itself', flat)
                self.assertIn("run it that way and give the person the path while it waits", flat)
                self.assertIn("otherwise use `connect --code` or `connect --usb`", flat)

    def test_step_2_passes_page_language(self):
        step_2 = dict(step_sections(skill_text()))[2]
        run = step_2.split("**Run**", 1)[1].split("**Done when**", 1)[0]
        self.assertIn("--lang es", run)
        self.assertIn("--lang en", run)
        self.assertIn("Spanish", run)

    def test_serial_is_global(self):
        """`--serial` is global: `cleanyourphone --serial x doctor`, never `doctor --serial x`."""
        texts = {
            "SKILL.md": skill_text(),
            "connect.md": (REFERENCES / "connect.md").read_text(encoding="utf-8"),
        }
        misplaced = re.compile(r"(?:cleanyourphone|cyp|phone\.py) (?!--serial)(?!connect\b)[a-z][^\n`]*--serial")
        for name, text in texts.items():
            for line in text.splitlines():
                if "rejected" in line or "(not `" in line:
                    continue  # lines that name the wrong form on purpose
                with self.subTest(file=name, line=line):
                    self.assertNotRegex(line, misplaced)
        self.assertIn("cleanyourphone --serial <serial>", texts["SKILL.md"])
        self.assertIn("adb -s <serial>", texts["SKILL.md"])

    def test_moved_content(self):
        """Old SKILL.md detail must survive in the reference it moved to."""
        expected = {
            "connect.md": ("_adb-tls-pairing._tcp", "Build number", "protocol fault", "Software information"),
            "triage.md": ("com.samsung.android.app.spage", "Recents", "resolve-activity", "documented"),
            "recovery.md": ("restore --from-backup", "safe mode", "pm enable", "docs/RESTORE.md"),
            "dns.md": ("private_dns_specifier", "cyp-check", "YouTube", "dns restore"),
            "manual-adb.md": ("pm list packages -f", "dumpsys device_policy", "animator_duration_scale",
                              "pm disable-user --user 0"),
            "feedback.md": ("scripts/feedback.py --yes", "explicit permission", "github.com/jparedesDS/cleanyourphone/discussions"),
            "ads.md": ("ads --json", "ads open", "--notifications", "silence_supported", "Google Play",
                       "Nothing is recorded"),
        }
        for name, needles in expected.items():
            text = (REFERENCES / name).read_text(encoding="utf-8")
            for needle in needles:
                with self.subTest(file=name, needle=needle):
                    self.assertIn(needle, text)

    def test_wave_a_guidance(self):
        """Only ads and spam first; silence, the 10-package reboot, bisect, recheck and export."""
        text = skill_text()
        steps = dict(step_sections(text))
        flat = {number: " ".join(body.split()) for number, body in steps.items()}
        for needle in ("ads --json", "references/ads.md", "cleanyourphone silence", "bisect",
                       "recheck", "reapply", "export"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertIn("HINT:", flat[3])
        offer = "If you're not sure what to remove, we can remove only the ads and spam (you untick anything you use)"
        self.assertIn(offer, flat[5])
        self.assertIn("ads --json", flat[5])
        self.assertLess(flat[5].index(offer), flat[5].index("What bothers you most"))
        for needle in ("cleanyourphone silence", "Android 13", "ads open <package> --notifications",
                       "More than 10", "reboot"):
            with self.subTest(step=6, needle=needle):
                self.assertIn(needle, flat[6])
        for needle in ("bisect start", "recheck", "reapply", "export", "backup"):
            with self.subTest(step=7, needle=needle):
                self.assertIn(needle, flat[7])

    def test_fix_round_guidance(self):
        """Restarts through `reboot --wait`, unsure rows unticked, manual steps undone by hand."""
        text = skill_text()
        steps = dict(step_sections(text))
        flat = {number: " ".join(body.split()) for number, body in steps.items()}
        self.assertIn("unknown means keep", flat[5])
        self.assertIn("you do this on the phone", flat[5])
        self.assertIn("cleanyourphone reboot --wait", flat[6])
        self.assertIn("cleanyourphone reboot --wait", flat[7])
        for raw in ("adb reboot", "wait-for-device", "sys.boot_completed", "adb shell sync"):
            with self.subTest(raw=raw):
                self.assertNotIn(raw, flat[7])
        for needle in ("wifi_dropped", "cleanyourphone connect --qr", "scan the code again", "undo by hand",
                       "adb kill-server", "Revocar autorizaciones de depuración USB", "NFC payment",
                       "Wi-Fi calling", "smartwatch", "always call"):
            with self.subTest(step=7, needle=needle):
                self.assertIn(needle, flat[7])
        self.assertIn("USB debugging (Security settings)", flat[2])
        self.assertRegex(flat[3], r"HINT:.*wait for \"done\"")
        self.assertIn("waits 15 s so the phone saves the changes", flat[7])
        self.assertIn("Exit 1: see `references/recovery.md`", flat[7])
        ads_lines = (REFERENCES / "ads.md").read_text(encoding="utf-8").splitlines()
        self.assertFalse([line for line in ads_lines if len(line) > 140 and not line.startswith(">")])
        stops = " ".join(text.split("## Stop conditions", 1)[1].split(chr(10) + "## ", 1)[0].split())
        self.assertIn("Unknown is not permission".lower(), stops.lower())
        self.assertIn("Ajustes", stops)
        self.assertIn("Never remove users with adb", stops)
        rule7 = " ".join(text.split("7. **Reboot", 1)[1].split("8. **", 1)[0].split())
        self.assertIn("more than 10", rule7)
        self.assertIn("docs/BATTERY.md", text)
        ads = " ".join((REFERENCES / "ads.md").read_text(encoding="utf-8").split())
        self.assertIn("If they are unsure about a row, untick it: unknown means keep.", ads)
        self.assertIn("Deja de funcionar:", ads)
        self.assertIn("lo haces tú en el teléfono", ads)

    def test_recovery_has_the_bisect_flow(self):
        text = (REFERENCES / "recovery.md").read_text(encoding="utf-8")
        for needle in ("bisect start", "bisect fixed", "bisect still-broken", "bisect status",
                       "bisect abort", "pending", "¿Sigue fallando?", "up to", "cleanyourphone restore"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)

class CommonPathTests(unittest.TestCase):
    def test_skill_mentions_common_path(self):
        text = skill_text()
        self.assertIn("cleanyourphone common --json", text)
        self.assertIn("references/common.md", text)

    def test_step_5_offers_common_next_to_ads(self):
        """The person is offered the common path in the Say line, not only the agent in Run."""
        flat = " ".join(dict(step_sections(skill_text()))[5].split())
        say = flat.split("**Say**", 1)[1].split("**Run**", 1)[0]
        offer = say.split('"', 2)[1]  # the first quoted sentence the agent says
        self.assertIn("ads and spam", offer)
        self.assertIn("common apps marked low risk", offer)
        self.assertNotIn("on any phone", offer)  # low risk is a label, not a promise for every phone
        self.assertIn("you see what each one stops and tick each one", offer)
        self.assertLess(say.index("common apps"), say.index("What bothers you most"))

    def test_no_profile_prefers_common_before_triage(self):
        flat = " ".join(dict(step_sections(skill_text()))[5].split())
        run = flat.split("**Run**", 1)[1].split("**Done when**", 1)[0]
        no_profile = run[run.index("No profile, or only a `documented` one"):]
        self.assertIn("offer `common` first", no_profile)
        self.assertLess(no_profile.index("common"), no_profile.index("list --state enabled"))
        self.assertLess(no_profile.index("common"), no_profile.index("references/triage.md"))

    def test_step_6_has_the_test_restart_for_common_rows(self):
        flat = " ".join(dict(step_sections(skill_text()))[6].split())
        line = flat[flat.index("`common` rows"):]
        line = line[:line.index("More than 10")]
        self.assertIn("after the first batch", line)
        self.assertIn("cleanyourphone reboot --wait", line)
        for check in ("calls", "SMS", "camera", "home screen"):
            with self.subTest(check=check):
                self.assertIn(check, line)

    def test_android_5_lists_only_commands_that_work(self):
        """On Android 5 `plan` and `common` exit 2: docs must not promise a report from them."""
        stops = " ".join(skill_text().split("## Stop conditions", 1)[1].split(chr(10) + "## ", 1)[0].split())
        android5 = stops[stops.index("Android 5 (SDK below 23)"):stops.index("Android 6–7")]
        self.assertIn("`doctor`, `probe`, `list` and `report` work", android5)
        self.assertIn("refuse", android5)
        triage = " ".join((REFERENCES / "triage.md").read_text(encoding="utf-8").split())
        self.assertIn("`doctor`, `probe`, `list` and `report` work", triage)
        self.assertNotIn("`doctor`, `plan` and `common` show a report", triage)
        changelog = " ".join((ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split())
        self.assertNotIn("`doctor`, `plan` and `common` show a report", changelog)

    def test_android_6_home_limit_is_documented(self):
        for path in (REFERENCES / "triage.md", REFERENCES / "common.md", ROOT / "docs" / "TROUBLESHOOTING.md",
                     ROOT / "README.md", ROOT / "README.es.md"):
            flat = " ".join(path.read_text(encoding="utf-8").split())
            with self.subTest(file=path.name):
                self.assertTrue("Always" in flat or "Siempre" in flat, path.name)
                self.assertIn("Android 6", flat)

    def test_never_recommended(self):
        """Global rule: never 'Recommended' / 'recomendado' in agent- or person-facing text."""
        files = [SKILL, ROOT / "README.md", ROOT / "README.es.md", *sorted(ROOT.glob("PROMPT*.md")),
                 *sorted(REFERENCES.glob("*.md"))]
        pattern = re.compile(r"recommended|recomendad[oa]s?", re.I)
        for path in files:
            with self.subTest(file=path.name):
                self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")), path.name)

    def test_references_common_exists_and_is_linked(self):
        path = REFERENCES / "common.md"
        self.assertTrue(path.is_file())
        self.assertIn("references/common.md", skill_text())
        body = path.read_text(encoding="utf-8")
        for needle in ("low", "care", "expert", "five", "reboot --wait", "restore", "bisect",
                       "Android 6–7: not yet tested on a real phone", "different_phone"):
            with self.subTest(needle=needle):
                self.assertIn(needle, body)
        self.assertNotIn("Recommended", body)


if __name__ == "__main__":
    unittest.main()
