# Wave A (safety and ads): implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Safer protected list, an ads/spam catalog with `ads`, reversible `silence`, brand hints, `bisect`, `recheck`/`reapply`/`export`/`import`, the skill updated, and the Windows app offering "Quitar anuncios" on any supported phone.

**Architecture:** New stdlib modules in `tools/` (`catalog.py`, `brand_text.py`, `bisect.py`, `upkeep.py`) and data in `catalog/ads.json`; `phone.py` keeps the write guards (`disable_one`, new `silence_one`) as the only write path; every new read command has `--json`. The app calls the CLI sidecar for all of it.

**Tech Stack:** Python 3.10+ stdlib, `unittest` (CLI); Python 3.12, PySide6, pytest + pytest-qt (app).

**Spec:** `docs/superpowers/specs/2026-11-29-wave-a-safety-ads-design.md`

## Global Constraints

- `tools/` stdlib only (vendored code only in `tools/_vendor/`). Windows/macOS/Linux. Fake-transport tests; no real phone or adb in tests.
- Every write path: backup for the current fingerprint, protected list, role holders, ≤5 packages per call/batch, verify after the batch, journal before the post-check, rollback on batch failure.
- Per-phone state keyed by `adb.device_key(serial)` (already on the branch); `write_json` is atomic.
- Never uninstall, `pm hide`, `pm suspend`, `pm clear`.
- Catalog text written from scratch; never copy UAD-ng (GPL-3.0) or android-debloat-list (AGPL-3.0) text or lists. Every catalog entry has ≥1 source (a `profiles/...json` path in this repo or a URL).
- Silence only on SDK ≥ 33 via `pm revoke <pkg> android.permission.POST_NOTIFICATIONS`; undo `pm grant`.
- `export` output contains no serial, fingerprint, device key or IP.
- CLI version `0.5.0`; app version `0.4.0`. Commit titles `area: what changed`; every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- SKILL.md ≤ 250 lines. Spanish with correct accents; neutral Spanish.
- No push, tag or publish until the maintainer's device test passes and they say go.

## Shared JSON shapes (contract for skill and app)

- `ads --json`: `{"brand": str, "sdk": int, "silence_supported": bool, "rows": [{"package", "kind", "action": "disable"|"silence", "name", "what", "breaks"}], "guides": [{"brand", "title", "steps": [str], "open": [{"package", "screen": "app"|"notifications"}]}]}` — texts in the `--lang` language.
- `bisect <sub> --json`: `{"state": "idle"|"testing"|"found"|"not_caused"|"aborted", "testing": [{"kind": "disabled"|"silenced", "package"}], "remaining": int, "steps_left": int, "culprit": {"kind", "package", "name"} | null, "pending": "<answer>" | null, "together": [{"kind", "package"}]}`; `steps_left` is the worst case ceil(log2 n)+1 (1 when n=1).
- `recheck --json`: `{"reenabled": [pkg], "unsilenced": [pkg], "protected_now": [{"package", "reason"}], "fingerprint_changed": bool, "bisect_in_progress": bool}`; while a search is in progress the apps it undid for a test are not listed, and `reapply` refuses.
- `import FILE --json`: `{"rows": [{"package", "kind": "disabled"|"silenced", "why", "installed": bool, "blocked": str|null}]}`.
- `reboot --wait --json`: `{"status": "ok"|"verify_failed"|"offline"|"unauthorized"|"wifi_dropped"|"timeout", "message": str, "next": str|null, "checks": [{"check", "status", "detail"}]}`; exit 0 for `ok`, 1 for `verify_failed`, 2 for the others; `checks` is filled only once the phone is back (`ok`, `verify_failed`); `next` is null for `ok`.
- `doctor`/`connect` hints: `{"code", "message", "next"}`; codes `xiaomi_security_settings`, `oplus_permission_monitoring`.

## Review Focus

1. A catalog app is the person's default browser/gallery or holds a role: `ads` must not offer to disable a role holder; silence must refuse dialer/SMS/HOME/IME holders.
2. After an OTA, journal packages may no longer exist: `reapply`, `recheck`, `bisect` skip missing packages with a message instead of dying mid-batch.
3. A bisect left half-way (agent session ends, cable unplugged): state persists per device key; `bisect status` resumes; `bisect abort` restores the pre-search state; `doctor` says a search is in progress.
4. `pm revoke` on an app that never requested POST_NOTIFICATIONS fails: treat as `SKIP <pkg>: nothing to silence`, not a batch failure; journal not written for it.
5. `import` given a malformed, huge (>1 MB) or other-format file: clear error, exit 2, nothing applied; unknown/uninstalled packages listed as not installed.

---

## Part A — CLI and skill (worktree `C:/Users/xht/Desktop/cleanyourphone-wave-a`, branch `feat/wave-a-safety-ads`)

### Task A1: Protected list expansion

**Files:** Modify `tools/protected.py`, affected `profiles/**/*.json`, regenerated `profiles/README.md` and `docs/PROFILES.md` (via `python scripts/update_profile_docs.py`), `docs/SAFETY.md`; Test `tests/test_phone.py` (or new `tests/test_protected.py`).

**Interfaces:** Produces `protected.SUFFIXES: dict[str, str]`; `reason(package)` checks EXACT, then PREFIXES, then SUFFIXES (`package.endswith(suffix)`); `patterns()` includes suffixes.

- [ ] **Step 1: Failing tests** `tests/test_protected.py`: each design §1 exact entry and prefix is protected (one assertion per name, e.g. `reason("com.xiaomi.finddevice")`, `reason("com.android.uwb.resources")`, `reason("com.samsung.android.timezone.data_R")`, `reason("com.android.overlay.circletosearch")`, `reason("com.android.updater")`); `reason("com.example.resourcesapp") is None` (suffix needs the dot); `patterns()` contains the `.resources` suffix.
- [ ] **Step 2: Run** `python -W error -m unittest discover -s tests -p test_protected.py -v` → FAIL.
- [ ] **Step 3: Implement.** Before adding a name, grep `profiles/` for it; keep only names found in a profile or a cited source (comment with the UAD-ng issue number / URL / profile path). Find the Oppo/OnePlus/Realme updater names in `profiles/oneplus/` dumps.
- [ ] **Step 4: Fix profiles.** `python tools/phone.py validate`; for every profile whose `disable`/`ask` holds a newly protected package, move it to `never` with an updated `why`; rerun validate → `OK`; run `python scripts/update_profile_docs.py`.
- [ ] **Step 5: Full suite** `python -W error -m unittest discover -s tests` → OK. List every touched profile in the commit body.
- [ ] **Step 6: Commit** `tools: protect packages that bricked phones in other tools`.

### Task A2: Ads catalog and loader

**Files:** Create `catalog/ads.json`, `tools/catalog.py`, `tests/test_catalog.py`; Modify `pyproject.toml` (data-files `"share/cleanyourphone/catalog" = ["catalog/*.json"]`), `MANIFEST.in`.

**Interfaces (produces):**
- `CATALOG_DIR: Path` (env override `CLEANYOURPHONE_CATALOG`, then repo `catalog/`, then the same share/ candidates as `profiles._profiles_dir`).
- `load_ads() -> dict` (raises `ValueError` with the file path on bad JSON).
- `validate_ads(data: dict) -> list[str]` (error strings; empty = valid).
- `brand_key(probe: dict) -> str`: from `probe["brand"]`/`probe["manufacturer"]` lower-case → `xiaomi` (xiaomi, redmi, poco), `samsung`, `oplus` (oppo, realme, oneplus), `motorola`, `transsion` (tecno, infinix, itel), `huawei` (huawei, honor), `vivo`, `google`, else `other`.
- `ads_rows(data, enabled: set[str], brand: str, lang: str, blocked: Callable[[str], str | None]) -> list[dict]` → rows for entries whose package is enabled, whose `brands` contains `brand` or `"any"`, and for which `blocked(pkg)` is None; sorted by kind then name.
- `guides_for(data, brand: str, lang: str) -> list[dict]`.

- [ ] **Step 1: Failing tests:** `test_shipped_catalog_is_valid` (`validate_ads(load_ads()) == []`); `test_validate_rejects` (missing `es`, protected package, invalid package name, no sources, duplicate package, guide `open` package not in entries, unknown `kind`/`default`) — one case each; `test_brand_key` (Redmi→xiaomi, realme→oplus, Infinix→transsion, HONOR→huawei, Nokia→other); `test_ads_rows_filters` (disabled package absent, protected absent via `blocked`, other-brand entry absent, `"any"` entry present, Spanish texts with `lang="es"`); `test_catalog_dir_override` (env var).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `tools/catalog.py` (dual import pattern) and write `catalog/ads.json` per design §2: coverage target Xiaomi/Redmi/POCO, Samsung, Oppo/Realme/OnePlus, Motorola, Transsion, Huawei/Honor, vivo, cross-brand preload stubs (`brands: ["any"]`), carrier stores. Seed `what`/`breaks` from this repo's profiles (`ask` rows' `why`/`breaks`) and vendor pages; Spanish written fresh. Guides per brand from design §2.
- [ ] **Step 4: Run** focused + full suite → OK; `python -m build` into a temp dir and confirm `catalog/ads.json` is in sdist and wheel data (Python tarfile/zipfile).
- [ ] **Step 5: Commit** `catalog: add an ads and spam catalog written from scratch`.

### Task A3: Baselines in backups and the journal rule

**Files:** Modify `tools/adb.py`, `tools/phone.py` (`cmd_backup`, `disable_one`); Test `tests/test_wave_a_baseline.py`.

**Interfaces (produces):**
- `adb.parse_notification_grants(dumpsys_text: str) -> dict[str, bool]` — from `dumpsys package` output: per `Package [name]` block, `android.permission.POST_NOTIFICATIONS: granted=true|false` under runtime permissions; packages without the line are absent.
- `adb.notification_grants(serial) -> dict[str, bool]` — `{}` when SDK < 33.
- Backup `meta.json` gains `"notifications": {pkg: bool}` and `"journal_disabled": [pkg]` (packages in `load_applied(serial)["packages"]` at backup time).
- `disable_one(..., journal_baseline: bool = False)`: when True and the package is in `applied["packages"]`, the "enabled in backup" check is skipped (the journal entry is the baseline). Default behaviour unchanged.

- [ ] **Step 1: Failing tests:** parse two packages from a captured `dumpsys package` sample (granted true/false, one without the permission); SDK 32 → `{}`; backup meta has both new keys; `disable_one(journal_baseline=True)` disables a journal package that the newest backup lists as disabled; without the flag it still prints `SKIP ... already disabled at backup time`; a package not in the journal is unaffected by the flag; `restore --from-backup` treats `journal_disabled` packages as candidates to enable.
- [ ] **Step 2–4:** Run → FAIL; implement; focused + full suite → OK.
- [ ] **Step 5: Commit** `tools: record notification state and the journal in backups`.

### Task A4: Silence and unsilence

**Files:** Modify `tools/phone.py` (new `silence_one`, `unsilence_one`, `cmd_silence`, `cmd_unsilence`, `cmd_restore`, `_restore_from_backup`, parser), `tools/extra.py` (`cmd_report` lists silenced), `tools/checks.py` if verify should list silenced as INFO; Test `tests/test_silence.py`.

**Interfaces:**
- Consumes A3 (`notification_grants`, meta `notifications`).
- Produces `silence_one(serial, package, meta, applied, why="manual", holders=None, ime=None, done=None) -> bool`, `unsilence_one(serial, package, applied, record=True) -> bool`; journal `applied["silenced"][pkg] = {"at", "why", "backup"}`; CLI `silence PKG [PKG...]` (≤5) and `unsilence PKG [PKG...]`.

Rules: SDK < 33 → message `silence_unsupported: Android 12 or older has no notification permission. Run: cleanyourphone ads open <pkg> --notifications` and exit 2. Refuse protected and role holders (DIALER, SMS, HOME, IME). Require backup for the current fingerprint. Skip (not fail) when the permission is already revoked or the app never requested it (Review Focus 4). Read back with `notification_grants` after the batch; any still granted → re-grant the batch and exit 2. `restore`: grant every silenced package back first, then enable packages; `--dry-run` lists `WOULD UNSILENCE`/`WOULD ENABLE`. `restore --from-backup`: propose re-granting packages that are `true` in the backup and `false` now; apply only with `--yes`.

- [ ] **Step 1: Failing tests** (fake device gains a per-package POST_NOTIFICATIONS state and `pm revoke/grant` handling): silence on SDK 33 revokes and journals; SDK 32 exits 2 with `silence_unsupported` and journals nothing; protected/role holder refused; >5 refused; never-requested package → SKIP, exit 0, not journaled; read-back failure re-grants the batch; restore order (grant then enable) and dry-run lines; from-backup regrant needs `--yes`; report lists silenced.
- [ ] **Step 2–4:** RED, implement, GREEN (focused + full).
- [ ] **Step 5: Commit** `tools: add silence and its undo`.

### Task A5: `ads` and `ads open`

**Files:** Modify `tools/extra.py` (subparsers `ads`, `ads open`), `tools/phone.py` if helpers needed; Test `tests/test_ads.py`.

**Interfaces:** Consumes A2 (`load_ads`, `brand_key`, `ads_rows`, `guides_for`), `protected.reason`, `adb.role_holders`/`default_ime`, profiles' `never` for the matching profile. Produces CLI `ads [--lang en|es] [--json]` (shape above) and `ads open PKG [--notifications]`.

- [ ] **Step 1: Failing tests:** rows exclude disabled, protected, role holders, IME, matching-profile `never` (Review Focus 1); `silence_supported` false on SDK 32 and `silence` rows then carry action `silence` still (the app decides how to show them); guides only for the phone's brand; `--lang es` texts; human output lists name, what, breaks, action; `ads open com.miui.msa.global` runs `am start -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:com.miui.msa.global`; `--notifications` runs `am start -a android.settings.APP_NOTIFICATION_SETTINGS --es android.provider.extra.APP_PACKAGE <pkg>`; invalid package name → exit 2, no adb call.
- [ ] **Step 2–4:** RED, implement, GREEN.
- [ ] **Step 5: Commit** `tools: show ad sources and open their settings on the phone`.

### Task A6: Brand hints

**Files:** Create `tools/brand_text.py`; Modify `tools/phone.py` (`cmd_doctor`, refusal messages in `disable_one`/`silence_one`), `tools/connect.py` (`connected` event `hints`); Test `tests/test_brand_hints.py`.

**Interfaces:** Produces `HINTS: dict[str, dict[str, tuple[str, str]]]` (code → lang → (message, next)); `brand_hints(probe: dict, props: dict[str, str]) -> list[dict]` (English `{code, message, next}`); `refusal_hint(brand: str) -> str | None` (one English line appended to a `SecurityException` refusal).

Rules: `xiaomi_security_settings` when `catalog.brand_key(probe) == "xiaomi"` and `props.get("persist.security.adbinput") != "1"`; `oplus_permission_monitoring` only as `refusal_hint("oplus")` (no prop unless a primary source documents one). Doctor prints `HINT: <message> Next: <next>`. `connect --json` `connected` carries `"hints": [...]` (add `hints` to the event contract in `references/connect.md`).

- [ ] **Step 1: Failing tests:** Xiaomi with prop `0` → hint; prop `1` → none; Samsung → none; a disable `SecurityException` on Redmi includes the Xiaomi hint; on realme includes the oplus hint; connected event JSON has `hints`.
- [ ] **Step 2–4:** RED, implement, GREEN.
- [ ] **Step 5: Commit** `tools: explain brand-specific refusals in plain words`.

### Task A7: Bisect

**Files:** Create `tools/bisect.py`; Modify `tools/extra.py` or `tools/phone.py` (subparsers), `tools/phone.py` `cmd_doctor` (search-in-progress line); Test `tests/test_bisect.py`.

**Interfaces:** Consumes `disable_one(..., journal_baseline=True)`, `enable_one(..., record=False)`, `silence_one`, `unsilence_one(record=False)`, `checks.verify_checks`, `adb.device_key`. Produces CLI `bisect start [--last-session] [--json]`, `bisect fixed`, `bisect still-broken`, `bisect status`, `bisect abort` (all accept `--json`; shape above). State file `STATE_DIR / "bisect.json"` `{"devices": {device_key: {...}}}`.

Algorithm (one reasonable implementation the tests pin): suspects S (list of `(kind, package)` from the journal; `--last-session` keeps entries whose `backup` equals the newest journal `backup` value). Each step: T = first ⌈|S|/2⌉ of S; undo T (enable/grant, not recorded), keep S\T changed; state `testing`. `fixed` → culprit ∈ T: S = T, re-apply nothing yet. `still-broken` → culprit ∉ T: re-apply T (disable/silence with journal baseline), S = S\T. When |S| = 1 after an answer: if the last answer was `fixed`, culprit = that suspect; it stays undone, its journal entry is removed and recorded under `applied["kept"][pkg] = {"at", "reason": "found by bisect"}`; every other original suspect is re-applied; state `found`. If S becomes empty via `still-broken`: re-apply everything, state `not_caused`. `abort`: re-apply every original suspect that is currently undone; state `aborted`. Verify after every step; a verify failure stops with the state saved.

- [ ] **Step 1: Failing tests:** 1, 2, 5 and 8 suspects reaching `found` for each possible culprit position (table-driven, with the fake device answering via the test); `not_caused`; `abort` mid-way restores; state survives a new process (reload from file); `--last-session` filter; missing package after OTA skipped with a message (Review Focus 2); doctor line when a search is active (Review Focus 3); JSON shape.
- [ ] **Step 2–4:** RED, implement, GREEN.
- [ ] **Step 5: Commit** `tools: find which change broke something`.

### Task A8: Recheck, reapply, export, import

**Files:** Create `tools/upkeep.py`; Modify subparsers, `cmd_doctor` (re-enabled and protected-now lines); Test `tests/test_upkeep.py`.

**Interfaces:** Produces `recheck(serial) -> dict` (shape above), CLI `recheck [--json]`, `reapply [--yes]`, `export [--out FILE]`, `import FILE [--json]`.

Rules per design §7 and §11: reapply requires backup for the current fingerprint, re-checks protected and roles, ≤5 batches with verify (reuse `apply_rows` with rows built from the journal and `journal_baseline=True`), skips missing packages; without `--yes` prints what it would do. `protected_now` lists journal packages now protected with `next: cleanyourphone enable <pkg>`. Export format `cleanyourphone-selection/1` with `brand`, `model`, `android`, `packages`, `silenced` only. Import: file ≤ 1 MB, JSON object, `format` exact, rows marked `installed` and `blocked` (protected reason / role holder), never applies (Review Focus 5).

- [ ] **Step 1: Failing tests:** recheck finds a re-enabled package and an un-silenced one; fingerprint change flagged; protected_now for a journal `com.android.updater`; reapply dry-run then `--yes` path through batches; reapply refuses without a backup for the new fingerprint; export contains none of serial/fingerprint/device key; import of malformed/huge/wrong-format files exits 2; import marks uninstalled and protected rows; doctor lines.
- [ ] **Step 2–4:** RED, implement, GREEN.
- [ ] **Step 5: Commit** `tools: survive updates and resets with recheck, reapply, export and import`.

### Task A9: Skill, references, docs and version

**Files:** Modify `SKILL.md`, `references/triage.md`, `references/recovery.md`, `references/connect.md` (hints field), create `references/ads.md`; `docs/CLI.md`, `docs/SAFETY.md`, `CHANGELOG.md` (`## 0.5.0 - Unreleased`), `tools/phone.py` `VERSION = "0.5.0"`, `tools/extra.py` `cmd_report` (degrade for an unidentified phone like doctor — deferred minor from Task 7b); Test `tests/test_skill.py`, `tests/test_docs.py`.

Content per design §8: Step 3 relays brand hints; Step 5 offers "only ads and spam" first (from `ads --json`, one checklist, one question per message); Step 6 uses `silence` for silence rows on Android 13+ and `ads open --notifications` steps otherwise, and the 10-package reboot rule; Step 7 adds bisect and recheck/reapply pointers.

- [ ] **Step 1: Failing tests:** `test_skill.py` — SKILL.md mentions `ads --json`, `silence`, `bisect`, `recheck`, still ≤ 250 lines, links `references/ads.md`; `test_docs.py` — CHANGELOG has `## 0.5.0`; `phone.VERSION == "0.5.0"`; `report` on an unidentifiable phone prints a notice and exits 0.
- [ ] **Step 2–4:** RED, write, GREEN (full suite, `validate`).
- [ ] **Step 5: Dry-read check** by the controller (fresh agent walking a Spanish-speaking Redmi owner through "remove only ads"); fix gaps.
- [ ] **Step 6: Commit** `skill: offer only ads and spam first, and explain silence, bisect and recheck`.

### Task A10: CLI branch verification

- [ ] Full suite, `validate`, build sdist + wheel, fresh-venv install: `cleanyourphone --version` → `0.5.0`; `cleanyourphone ads --help`; wheel contains `share/cleanyourphone/catalog/ads.json` and `THIRD_PARTY_NOTICES.md`.
- [ ] Whole-branch review (controller), one fix wave.

---

## Part B — App (worktree `C:/Users/xht/Desktop/cleanyourphone-app-wave-a`, branch `feat/wave-a-app` from `feat/qr-connect`)

### Task A11: CLI client and models for wave A

**Files:** Modify `src/cleanyourphone_app/services/cli.py`, `src/cleanyourphone_app/domain/models.py`, `tests/fakes/fake_cli.py`; Test `tests/test_cli.py`, `tests/test_models.py`.

**Interfaces (produces):** `AdsData.from_dict`, `AdsRow`, `AdsGuide`; `BisectState.from_dict`; `RecheckData.from_dict`; `ImportPlan.from_dict`; `CliClient.ads(lang) -> AdsData`, `ads_open(package, notifications: bool) -> CliResult`, `silence(packages) -> CliResult` (≤5, raises `ValueError` otherwise), `unsilence(packages)`, `bisect(sub: Literal["start","fixed","still-broken","status","abort"], last_session=False) -> BisectState`, `recheck() -> RecheckData`, `reapply() -> CliResult` (with `--yes`), `export(path) -> CliResult`, `import_plan(path) -> ImportPlan`. Shapes from "Shared JSON shapes".

- [ ] TDD per method with the fake sidecar (argv, parsing, error on bad JSON, ≤5 guard); full suite; commit `cli: call the wave A commands`.

### Task A12: Support decision and the ads path

**Files:** Modify `domain/support.py` (`decide_support` returns `reason="ads_only"`, `allowed=True` for a supported phone with no device/documented profile), `domain/session.py` (path: `profile` | `ads`), `ui/pages/check.py`, new `ui/pages/ads_review.py`, `ui/pages/apply.py` (batches of `disable` and `silence`), `ui/pages/done.py`, i18n en/es; Test `tests/test_support.py`, new `tests/test_ui_ads.py`, `tests/test_ui_apply.py`.

Rules: TV/managed/multi-user/old Android still block. Profile phones see both choices ("Quitar solo anuncios" recommended first, then the profile review). Ads review: rows from `ads`; `disable` rows ticked; `silence` rows ticked with label "Silenciar" when `silence_supported`, otherwise unticked "Abrir en el móvil" steps (not journaled; Done lists them as "lo desactivaste tú"). Apply splits into ≤5 batches per action, calls `disable`/`silence`, verifies via the CLI's own checks, stops on the first failed batch (existing pattern).

- [ ] TDD; full suite; commit `ads: remove ads and spam on any supported phone`.

### Task A13: Guides and brand hints

**Files:** new `ui/pages/guides.py`, Modify `ui/pages/check.py` (hints from `connect`/`doctor` data the app already has, or a `doctor --json`-free path: use the `hints` from the `connected` event stored in the session), i18n; Test `tests/test_ui_guides.py`.

Rules: one guide per screen section, numbered steps, an "Abrir en el móvil" button per `open` entry (`ads_open`), real screenshots shown when `resources/ads/<brand>-<n>.png` exists (none bundled yet). Hints shown on Check as plain "Antes de seguir" notes.

- [ ] TDD; full suite; commit `guides: show the phone's own ad switches`.

### Task A14: Something doesn't work, export/import, recheck banner

**Files:** new `ui/pages/bisect.py`, Modify `ui/pages/done.py`, `ui/main_window.py` (launch banner), i18n; Test `tests/test_ui_bisect.py`, `tests/test_ui_done.py` (create if absent).

Rules: bisect wizard one question per screen ("¿Sigue fallando?" Sí / "No, ya funciona"), shows "about N tests", result in plain words, abort button; export/import via file dialogs (import shows the plan rows; applying goes through the normal ads/apply pages); banner on connect if `recheck` finds `reenabled`/`unsilenced` ("El sistema volvió a activar N apps" → backup → `reapply`) or `protected_now` ("N apps no deberían estar desactivadas" → `enable`).

- [ ] TDD; full suite; commit `done: find what broke, save a selection and survive updates`.

### Task A15: App version and docs

- [ ] `__version__ = "0.4.0"` and every app pin (same places as 0.3.0); README/README.es describe "Quitar anuncios" on any phone, silence, guides, "Algo no funciona"; sidecar pin unchanged until CLI 0.5.0 exists. Full suite; commit `release: prepare 0.4.0 with ads on any phone`.
- [ ] Whole-branch review (controller), one fix wave.

---

## Gate: maintainer device test (Android 11 and Android 16)

`ads` on both; `ads open` both screens; `silence`/`unsilence` on 16 and `silence_unsupported` on 11; a 3-package bisect with harmless packages; `recheck` after re-enabling one package by hand; real screenshots of each phone's ad-settings screens (`adb exec-out screencap -p`, settings screens only, reviewed before commit). Then, on the maintainer's go-ahead: release CLI 0.4.0, then 0.5.0; pin the app; release app 0.3.0 and 0.4.0 (or a combined 0.4.0 if the maintainer prefers).
