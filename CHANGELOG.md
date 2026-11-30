# Changelog

All notable changes to CleanYourPhone are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## 0.6.1 - 2026-11-30

### Fixed

- An installed CLI (`pipx install cleanyourphone`) refused `common` and failed `validate` with
  "source file does not exist": installed profiles have no brand folders, and the package catalog
  looked for them inside one. Source checkouts and the Windows app were not affected.

## 0.6.0 - 2026-11-30

### Added

- `cleanyourphone common [--all] [--lang en|es] [--json]`: low-risk apps on any phone, with no
  profile needed, from a new catalog written from scratch (`catalog/packages.json`, 422 entries, each
  with a source and the risk words `low`, `care` or `expert`). It leaves out protected packages, role
  holders, the keyboard, a profile's `never` list, apps `bisect` found to be needed and apps already
  changed. It may list apps the person installed themselves, since many brands preload ordinary
  removable apps. It never applies anything. `references/common.md` and a third choice in Step 5 of
  `SKILL.md` ("common apps, low risk") cover how to show it, batches of five, and a test restart
  (`reboot --wait`, then calls, SMS, camera and home screen) after the first batch.
- Names: `plan`, `ads`, `common`, `bisect` and `report` show app names from the catalog; `plan` and
  `report` JSON carry `name` (`{en, es}`) when the catalog knows the package. A package in both
  catalogs has one name everywhere: `validate` rejects a `packages.json` name that differs from
  `ads.json`.
- Android 6 and 7: the CLI can change apps there, with older role commands. The label "Android 6–7:
  not yet tested on a real phone" appears in `doctor`, `common` and `plan` (`plan --json` adds
  `tested_android`). Android 6 reads the Home app only from a Home app chosen with "Always"; without
  one, `plan`, `common` and every change refuse until the person presses Home, picks the launcher and
  taps "Always". Android 5 is read-only: only `doctor`, `probe`, `list` and `report` work; `plan` and
  `common` exit 2 and nothing changes. Android 10 and newer with an unreadable role service still
  refuses. Android 10–13 whose `cmd role` has no `get-role-holders` (`Unknown command`) read the
  role holders from `dumpsys role` (user 0), or with the older role reads when that dump cannot be
  parsed; from Android 14 that answer refuses.
- `bisect restart` and the `unsure` state: when an app in a search can no longer be changed, the
  search says so, names no culprit and `restart` searches again without it. `--json` adds `dropped`.
  `verify` stays quiet about apps a search turned back on.
- `reboot --wait` reports `different_phone` when another phone comes back after the restart.
- `reboot --wait` waits, within its own `--unlock-timeout` (default 180 s, started once the phone has
  booted, so a slow boot does not use it up), for the first unlock after the restart on Android 9+
  (`sys.user.0.ce_available`) and asks once: "Unlock the phone with your PIN, pattern or
  password." (`--lang es`). Never unlocked in time: new status `locked` (exit 2, nothing verified)
  instead of `ok` with an SMS WARN. Callers must treat `locked` like the other non-ok statuses. A phone that drops off USB during the
  unlock wait is `disconnected` (or `unauthorized` when adb says so), not `locked`: `locked` now
  means the phone answered and was not unlocked.
- On Android 10–13 the `roles` header and the `plan` note say what was read (`dumpsys role`, or the
  older Android commands) instead of "`cmd role` unavailable".
- 19 new documented profiles for OPPO, vivo, TECNO, Infinix and Motorola (176 in all). realme and
  Honor have none yet: they use the generic profile plus `common`.

### Changed

- Docs no longer say "Android 8+": 6 and newer can change apps, 5 is read-only, and 6–7 are not yet
  tested on a real phone. `SKILL.md` needs CLI `0.6.0`.

## 0.5.0 - 2026-11-30

### Added

- `cleanyourphone ads`: shows the ad and spam sources on this phone from a new catalog written from
  scratch (`catalog/ads.json`), with what each app is and what stops working, in English or Spanish,
  plus step-by-step guides for each brand's own ad switches. `ads open` opens an app's info or
  notification screen on the phone. It never changes anything by itself.
- `cleanyourphone silence` / `unsilence`: on Android 13 and newer, turn off an app's notifications
  instead of the whole app. Never on alarm apps, the dialer, SMS app, launcher or keyboard.
  `restore` turns them back on too.
- Brand hints: `doctor`, `connect` and refused changes explain brand settings in plain words, such
  as Xiaomi's "USB debugging (Security settings)" and Oppo/Realme/OnePlus permission monitoring.
- `cleanyourphone bisect`: when something stops working later, finds which change caused it, one
  short test at a time, and can be resumed or stopped (`bisect abort`) at any point.
- `cleanyourphone recheck` and `reapply`: after a system update, see what the phone turned back on
  and turn it off again through every guard. `export` and `import`: keep your choices in a file
  (no serial or fingerprint) and plan them on a phone after a reset.
- `references/ads.md`: how the skill relays the ads list, silence and the brand guides.
- `cleanyourphone reboot --wait`: restarts the phone once, waits a bounded time and checks it, with a
  plain next step when the phone does not come back (locked, not authorised, Wi-Fi dropped).

### Changed

- `SKILL.md` offers "only the ads and spam" first in Step 5: one checklist the person unticks, safe
  for anyone on any phone. Step 6 silences on Android 13+, opens the notification screen on 8 to 12,
  and reboots after the first 10 packages. Step 7 explains `bisect`, `recheck` and `export`.
- The protected list grew: system updaters, packages that left phones in a boot loop with other
  tools, and resource and overlay packages.
- `report` writes a report and exits normally when the phone cannot be identified over Wi-Fi, like
  `doctor`, instead of stopping.

## 0.4.0 - 2026-11-30

### Added

- `cleanyourphone connect`: `--qr` pairs over Wi-Fi by scanning a QR code (Android 11+), `--usb`
  waits for a cable and says in plain words what is wrong (debugging off, not authorised, offline,
  no data, missing driver, not seen), and `--code` is the six-digit fallback. `--json` events for
  agents. It never changes the phone.
- `references/`: connect, triage, recovery, DNS, manual ADB and feedback detail, opened only when a
  step needs it.

### Changed

- `SKILL.md` is now a guided 7-step route (Prepare, Connect, Check, Back up, Choose, Apply, Finish)
  that asks one question at a time and uses plain words. The raw `adb` commands moved to
  `references/manual-adb.md`.
- `PROMPT.md`, `PROMPT.es.md`, the READMEs and `docs/CONNECT.md` lead with `connect`.
  `docs/CONNECT.md` documents `--serial` as a global option placed before the command.

### Fixed

- The undo journal, the Private DNS record and the backup lookup are keyed by a hash of the phone's
  serial number instead of the ADB connection name, so `restore` and `disable` still find them after
  reconnecting over Wi-Fi or USB. Older records move over on first use; the state files hold no raw
  serial number.

### Known limits

- USB was not tested on Android 8-10. Reports are welcome.

## [0.3.4] - 2026-11-11

### Added

- Moto G75 5G (`paros`, Android 16) as a documented profile built from an Android 16
  firmware dump. It never auto-applies and asks before every package.

## [0.3.3] - 2026-11-11

### Changed

- Project homepage, README links and feedback links now use <https://cleanyourphone.org/>.

### Added

- `docs/FEEDBACK.md` and `scripts/feedback.py`: opt-in feedback and profile checklists for the
  Cloudflare Worker, with a preview, explicit `--yes` and common-identifier redaction.
- README links and screenshots for the optional Windows app, documented-profile mode, feedback and
  the current website assets.

## [0.3.2] - 2026-11-10

### Fixed

- `plan --json` keeps stdout valid JSON on Android versions without `cmd role`; the fallback note now
  goes to stderr.

## [0.3.1] - 2026-11-10

### Fixed

- `dns restore` clears the Private DNS specifier when the original state had none, instead of leaving
  the ad-blocking hostname behind.
- `dns check` uses a fresh wildcard ad subdomain, so a cached `doubleclick.net` answer no longer
  reports a working ad blocker as inactive.

## [0.3.0] - 2026-11-10

### Added

- `dns providers` with AdGuard, AdGuard Family, Control D and Mullvad presets.
- `dns check` distinguishes an ad domain blocked from a control domain that cannot be tested.
- `bench snapshot`, `bench compare` and `bench list` for local before/after measurements.
- `docs/ADS.md` and `docs/BENCH.md`, plus raw-ADB procedures in `SKILL.md`.

### Changed

- `dns set` accepts a preset alias as well as a hostname and points undo at `dns restore`.
- Bench reports are local and approximate, with no serial, fingerprint or causal performance claim.

## [0.2.2] - 2026-11-10

### Changed

- Published to PyPI: `pipx install cleanyourphone` installs the CLI and the `cyp` alias.
- `README.md`, `README.es.md` and `docs/CLI.md` now install from PyPI instead of the Git URL.
- `docs/RELEASING.md` and `tests/test_docs.py` now document and guard the PyPI release flow.
- Final logo system and palette: graphite `#121316` shared with CleanYourMail, purple `#A78BFA`,
  white `#F3F1EC` and a light purple `#C4B5FD` tint only for `ASK`. The sparkle is replaced by a
  contained return arrow, and the wordmark tints **Phone** in the logo purple. Primary, mark-only,
  monochrome, favicon and horizontal lockup assets are included. The brand rules are in
  `docs/BRAND.md`.

## [0.2.1] - 2026-11-02

### Added

- `restore --from-backup DIR`: if the undo journal is lost, compare the backup's pre-session
  disabled list with the phone, show the difference and require `--yes` before enabling anything.
  It refuses a backup from a different build or phone.
- Backups now record the Private DNS state, so a backup-based restore can put DNS back as well.

### Changed

- `SKILL.md` now has an explicit "If something breaks" section and distinguishes the backup
  baseline from the exact undo journal.
- `docs/RESTORE.md` and `docs/CLI.md` document the backup-based recovery path.
- `--version` now reports 0.2.1.

## [0.2.0] - 2026-11-02

### Added

- Installable CLI via `pyproject.toml`: `pipx install git+https://github.com/jparedesDS/cleanyourphone.git`
  adds the `cleanyourphone` command and the short alias `cyp`. `python -m cleanyourphone` works too.
- `wizard` command: detects the phone, chooses an exact profile, creates a backup, offers the tested
  `disable` list as one batch and asks for every user-facing package individually.
- `docs/CLI.md`: install, wizard, file locations, environment overrides and uninstall.
- CI job that builds and installs the wheel, then runs `cleanyourphone validate` from outside the repo.

### Changed

- `apply` and `wizard` share the same `apply_rows` batch, role-check, verification and rollback path.
- An installed CLI writes backups to `~/.cleanyourphone/backup` and battery reports to
  `~/.cleanyourphone/battery`; a source checkout keeps `backup/` and `battery/` at the repo root.
- Installed profiles are read from the package data in `share/cleanyourphone/profiles`; a source
  checkout keeps using `profiles/`.
- `--version` now reports 0.2.0.

## [0.1.1] - 2026-11-02

### Added

- Simulated-device test harness in `tests/test_simulation.py` and `docs/SIMULATION.md`: 8 scenarios
  plus a plan sweep over all 156 profiles. It checks plan/apply/verify/restore, the protected list,
  role holders, backup requirement, batch limits, managed phones and tablets without a real phone.
- The simulator records any unknown or dangerous ADB command (`pm uninstall`, `pm hide`, `pm clear`,
  `fastboot`, `reboot`) and fails the test if one appears.
- Catalog test in `tests/test_phone.py`: every profile codename must appear in its
  `fingerprint_regex` or a primary source, so a dead profile cannot pass CI again.
- GitHub Actions now runs the test suite on Python 3.14.

### Changed

- Stable, readable ids for the Redmi K20 Pro (global/India), Redmi Note 9 Pro (global/India) and
  Redmi 9T Android 10 variants.
- Added regional-model notes to Redmi 15C, Redmi Note 15 and Note 15 Pro.
- Corrected `redmi-9t-android-10` to the `lemon` codename (Redmi 9T NFC). The Android 12 profile
  `redmi-9t` remains `lime`.
- Corrected the `samsung-sm-m146b` source note from `essi` to `m14x`.
- Corrected stale catalog rows for `redmi-k20-pro` (`raphael`, not `raphaelin`) and
  `redmi-9t-android-10`.
- Localized READMEs now highlight their own language in the language selector.
- `--version` now reports 0.1.1.

### Removed

- `profiles/redmi/redmi-pad.json`: the profile claimed the `yunluo` codename but was built from the
  `mihal` firmware dump, so it could never match a real Redmi Pad. The catalog now has 156 profiles.

## [0.1.0] - 2026-10-30

The first public release.

### Added

- **The skill.** `SKILL.md`, `PROMPT.md` and `PROMPT.es.md` teach coding agents to identify an
  Android phone, back it up, review a package plan and disable preinstalled OEM packages over ADB.
- **The CLI.** `python tools/phone.py` with `doctor`, `probe`, `backup`, `list`, `roles`, `plan`,
  `apply`, `disable`, `enable`, `restore`, `verify`, `battery`, `dns`, `report`, `profiles`,
  `protected` and `validate`. Stdlib only.
- **Safety guardrails.** The protected list, role checks (dialer, SMS, Home, keyboard), backup
  requirement, five-package batches and the append-only undo journal.
- **157 profiles.** Google, Samsung, Xiaomi, Redmi, POCO and OnePlus, Android 8–16, including 11
  tablet profiles. Only four are `device`-tested; the rest are documented from primary firmware
  dumps and never auto-apply.
- **Bilingual website.** <https://cleanyourphone.org/> with a before/after demo,
  brand tabs, safety model, profile catalog and FAQ.
- **Documentation.** Safety, restore, battery, ROMs, FAQ, troubleshooting, profile rules, a
  model-by-model catalog in `docs/PROFILES.md` and localized README front pages in ten languages.
- **Repository automation.** Profile validation, a batch profile builder, catalog-consistency tests
  and GitHub Actions on Linux, macOS and Windows.

### Safety

- Disable, never uninstall. The only state change is `pm disable-user --user 0`; `pm enable` is the
  undo.
- No root, bootloader unlock, custom ROM, Magisk, Shizuku or flashing.
- No telemetry, account, analytics or third-party API.
- No package from the protected list in `disable` or `ask`; no dialer, SMS, Home or keyboard role
  holder is disabled.
- A documented profile never auto-applies, has no `disable` list and asks for every package.

[0.3.4]: https://github.com/jparedesDS/cleanyourphone/releases/tag/v0.3.4
[0.3.3]: https://github.com/jparedesDS/cleanyourphone/releases/tag/v0.3.3
[0.2.1]: https://github.com/jparedesDS/cleanyourphone/releases/tag/v0.2.1
[0.2.0]: https://github.com/jparedesDS/cleanyourphone/releases/tag/v0.2.0
[0.1.1]: https://github.com/jparedesDS/cleanyourphone/releases/tag/v0.1.1
[0.1.0]: https://github.com/jparedesDS/cleanyourphone/releases/tag/v0.1.0
