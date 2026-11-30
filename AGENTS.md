# AGENTS.md

Instructions for coding agents working **on this repository**. If you are here to clean a phone,
stop: read [SKILL.md](SKILL.md) or [PROMPT.md](PROMPT.md) and follow those instead. This file is for
changing the repo.

## What this project is

CleanYourPhone is a **skill**, not an app. People give `SKILL.md` to their coding agent; the agent
uses ADB to disable preinstalled Android packages with `pm disable-user --user 0`, optionally sets
Private DNS, verifies the phone, and can undo everything. There is no APK, no root, no uninstall,
no custom ROM, and no background service.

The product is the text in `SKILL.md` plus the guardrails in `tools/`. A change that makes the skill
longer without making it safer or clearer is probably a bad change.

## Repo map

| Path | What it is |
|---|---|
| `SKILL.md` | The skill. Agent-agnostic procedure and safety rules. |
| `PROMPT.md`, `PROMPT.es.md` | The short prompt people paste into an agent that does not support skills, in English and Spanish. |
| `README.md`, `README.es.md` | Front page and Spanish translation. |
| `CLAUDE.md` | Short Claude Code entry point. `AGENTS.md` remains canonical. |
| `tools/phone.py` | Cross-platform ADB CLI: `doctor`, `probe`, `backup`, `list`, `roles`, `plan`, `apply`, `wizard`, `connect`, `disable`, `enable`, `silence`, `unsilence`, `restore`, `verify`, `ads`, `common`, `bisect`, `recheck`, `reapply`, `export`, `import`, `reboot`, `battery`, `dns`, `report`, `profiles`, `protected`, `validate`. Stdlib only. |
| `tools/connect.py`, `tools/qr.py` | `cleanyourphone connect`: QR pairing, USB diagnosis and the event codes; `qr.py` is a small QR encoder. Stdlib only. |
| `tools/catalog.py` | Loads and validates `catalog/ads.json` and builds the `ads` rows and brand guides for a phone. |
| `tools/brand_text.py` | Brand hints in English and Spanish (`xiaomi_security_settings`, `oplus_permission_monitoring`) for `doctor`, `connect` and refusals. |
| `tools/silence.py` | `silence` / `unsilence`: revoke or grant `POST_NOTIFICATIONS` on Android 13+, never on alarm apps or role holders. |
| `tools/bisect_search.py` | `bisect start/fixed/still-broken/status/abort` and `bisect restart` (after the `unsure` state): finds which change broke something; state per device key, resumable. |
| `tools/common.py` | `common [--all] [--json]`: low-risk apps from `catalog/packages.json` for any phone (SDK 23+); read-only. |
| `tools/upkeep.py` | `recheck`, `reapply`, `export`, `import`: after an update, a reset or for another phone. |
| `tools/reboot.py` | `reboot --wait [--timeout SECONDS]`: sync, one restart, bounded waits (each adb call bounded by the time left), then `verify`; plain reasons (`offline`, `unauthorized`, `wifi_dropped`, `timeout`, `different_phone`, `disconnected`, `locked`: waits for the first unlock on Android 9+). |
| `catalog/` | `ads.json`: ad and spam sources with en/es texts and brand guides; `packages.json`: common preinstalled apps with risk `low`/`care`/`expert`. Written from scratch; every entry has at least one source. Never copy UAD-ng or android-debloat-list text. |
| `references/` | Detail the guided 7-step `SKILL.md` links to: `connect.md`, `triage.md`, `ads.md`, `common.md`, `recovery.md`, `dns.md`, `manual-adb.md`, `feedback.md`. |
| `tools/protected.py` | The packages that must never be disabled, with a reason for each. Imported by the CLI and the tests. |
| `pyproject.toml` | Installs the same CLI as `cleanyourphone` and `cyp`; source stays in `tools/`. |
| `profiles/` | One JSON file per model/firmware. `verification`, `sources`, `disable`, `ask`, `never`. |
| `scripts/` | Maintainer tools only. `dump_inventory.py` builds documented-profile drafts from Android Dumps. Not used at runtime. |
| `docs/` | `SAFETY.md`, `RESTORE.md`, `BATTERY.md`, `ROMS.md`, `FAQ.md`, `TROUBLESHOOTING.md`, `CONNECT.md`, `FEEDBACK.md`, `ADS.md`, `BENCH.md`, `CLI.md`, `RELEASING.md`, `BRAND.md`. |
| `tests/` | Python `unittest` suite for the pure logic: protected list, role conflicts, profile matching, verification rules, command building. |
| `backup/` | Created at runtime. Never commit it. It contains the person's package list and settings. |

## Hard rules

Never do these in a PR or in a profile:

- **No uninstall.** No `pm uninstall`, `pm uninstall --user 0`, `pm hide`, `pm block`, `pm clear`.
  The only state change is `pm disable-user --user 0` and its undo `pm enable`.
- **No root, no ROM, no bootloader unlock, no flashing, no Magisk, no Shizuku requirement.**
  `docs/ROMS.md` may explain the options; the skill must not execute them.
- **No package on the protected list.** `tools/protected.py` is the source of truth. Do not add an
  override flag, an `--i-know-what-i-am-doing`, or a "but this one is safe" exception.
- **No role-breaking change.** A profile may not disable the current dialer, SMS app, HOME app or
  IME. The CLI checks this; keep the check.
- **No secrets or identifiers** in profiles, docs, tests or screenshots: no serial numbers, IMEI,
  Android ID, MAC addresses, Wi-Fi names, account emails, phone numbers, IP addresses, ADB keys.
- **No prebuilt binaries or APKs** in the repo. Everything is source.
- **No telemetry, analytics or network calls** in `tools/phone.py`. It talks to `adb` and nothing
  else. Do not add a dependency that phones home.
- **No "double battery" claims.** `docs/BATTERY.md` sets the measurement method and the realistic
  range. A profile note may say "tested", not "miraculous".
- **No advice that bypasses Play Integrity, banking checks or app protection.** `docs/ROMS.md` can
  explain the trade-off; it must not provide a bypass recipe.
- **No changes to the safety rules in `SKILL.md`** without an issue and a maintainer review. Those
  rules are the product.
- **No recovery path may depend on a single file.** `restore --from-backup` must keep working when
  `~/.cleanyourphone/applied.json` is lost; it compares the backup baseline and requires `--yes`.

## Profiles

A `device` profile is a claim that a package list was tested on a real model and firmware. Do not
invent one. A `documented` profile is a package list built from a primary firmware dump; it is not a
test claim.

Required fields: `id`, `brand`, `model`, `android`, `fingerprint_regex`, `tested`, `disable`, `ask`,
`never`, `notes`, plus `verification`. See `profiles/README.md` and `profiles/schema.json`.

- `verification` is `device`, `documented` or `reference`.
- `disable` entries must say **why** and **what breaks**; only `device` profiles may have them.
- `ask` entries are the default for anything user-facing or dependency-heavy.
- `never` entries are per-model additions to the global protected list, not replacements.
- A profile that disables a role holder is invalid.
- If a package is region- or carrier-specific, say so in `notes`; do not put it in `disable`.
- A profile is versioned by fingerprint, not by marketing name. An OTA can change package names.
- Auto-apply requires `verification: device` and the phone build to appear in `tested`. On any other
  build, use `plan` and `disable` one package at a time. `auto_apply: false` marks a family profile.
- A `documented` profile must have `tested: []`, `disable: []`, `auto_apply: false`, a non-empty
  `ask` list and at least one primary `source`. Every `ask` package must appear in the dump.
- `reference` is reserved for the generic profile: `generic: true`, no `disable`, no `tested`.
- Use `scripts/dump_inventory.py` to build a draft; curate every `why`/`breaks` by hand.

## Tests

```bash
python -m unittest discover -s tests -v
```

The suite must pass on Windows, macOS and Linux. It must not need a phone or a real `adb`; use the
fixtures in `tests/`. Add a test for every new guard, parser or profile rule.

Vendored pure-Python, licence-compatible code may live in `tools/_vendor/` with its licence header and an entry in `THIRD_PARTY_NOTICES.md`; nothing is downloaded or installed at runtime.

`tests/test_simulation.py` runs the real CLI against a fake ADB transport (see
[docs/SIMULATION.md](docs/SIMULATION.md)). It may prove plan/apply/restore and guardrail behaviour,
but it must **never** promote a profile to `verification: device`; that still needs a real phone and
the checklist in `profiles/README.md`.

Also run, without a phone:

```bash
python tools/phone.py --help
python tools/phone.py protected
python tools/phone.py profiles
python tools/phone.py validate
python tools/phone.py wizard --help
python scripts/dump_inventory.py --help
```

`plan`, `doctor`, `probe` and everything that changes the phone need a connected device. They must
fail with a clear message and exit code 2 when there is none.

## Commit and PR style

- Titles: `area: what changed`, e.g. `profiles: add Samsung SM-S918B (One UI 7)`,
  `tools: refuse to disable a role holder`, `docs: explain the Private DNS undo`.
- The body says what changed, the model/Android version it was tested on, and the command used.
- One topic per PR. A profile and a tool fix for that same model can be one PR.
- Contributions are MIT.

## Where to ask

Open a GitHub Discussion for questions. Open an issue before changing `SKILL.md` safety rules, the
protected list, or the role checks. Security problems go privately, per `SECURITY.md`.
