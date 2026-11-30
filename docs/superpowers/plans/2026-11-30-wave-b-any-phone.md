# Wave B: any phone — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let any phone be cleaned safely:
- a cross-device en/es catalog;
- a low-risk "common apps" path for phones without a profile;
- new documented profiles for missing brands;
- Android 6–7 over USB and a read-only Android 5;
- two bisect fixes;
- the Windows app updated to match.

**Architecture:** CLI first, as in wave A. Data lives in `catalog/packages.json` and `profiles/`. There is one new read command, `common`, and every write still goes through `disable`/`enable` and their guards. The app calls the CLI and gates the new features on sidecar ≥ 0.6.0.

**Tech Stack:** Python 3.10+ stdlib (`tools/`), `unittest` with the fake transport; app: PySide6, pytest/pytest-qt.

**Spec:** `docs/superpowers/specs/2026-11-30-wave-b-any-phone-design.md` (read sections 1–9 before any task).

## Global Constraints

- `tools/` stays stdlib only, with no network calls; `scripts/` may download (maintainer helpers).
- Never uninstall, hide, suspend or root. Android 5 (SDK 21–22) and older are read-only.
- Every write goes through the existing guards:
  - a backup for the current fingerprint;
  - `tools/protected.py`;
  - role holders and the keyboard (an unreadable role means refuse);
  - ≤ 5 packages per batch, then `verify`;
  - rollback on failure;
  - the journal keyed by `adb.device_key`.
- Risk words are `low` / `care` / `expert`. Never write "Recommended" or "recomendado".
- Catalog text is written from scratch: do not copy UAD-ng (GPL-3.0), android-debloat-list (AGPL-3.0) or Canta (LGPL). CleanYourTV (MIT) is allowed with attribution.
- Every catalog entry has en and es text and at least one source.
- `--json` output uses stable codes and keys; human text is English unless `--lang es`.
- SKILL.md keeps its 7-step shape and stays ≤ 250 lines.
- Versions: CLI `0.6.0`, app `0.5.0`. The app enables wave B only with sidecar ≥ `0.6.0` (numeric compare), and an older sidecar keeps the exact 0.4.0 behaviour.
- The app's sidecar pin stays `v0.3.4` (it moves only at release).
- The Android 6–7 label is `"Android 6–7: not yet tested on a real phone"`, in Spanish `"Android 6–7: aún no probado en un móvil real"`.
- The Android 5 text is "Android 5: CleanYourPhone can only show a report on this phone; it cannot turn apps off without root."
- Tests:
  - CLI: `python -m unittest discover -s tests -p "<file>"`, then the full suite and `python tools/phone.py validate`;
  - app: `PYTHONPATH=src python -m pytest`.
- Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No push, tag or branch switch.

## Review Focus

1. **A phone whose brand maps to `other`** sees only `brands: ["any"]` rows in `common`. Vendor-only entries must never leak to it.
2. **A role holder or the keyboard that is also a catalog `low` entry** is never listed by `common`. An example is a vendor launcher a person set as Home on another phone.
3. **SDK 23 with an unreadable HOME** (no `cmd`) refuses every write and `common`. It never assumes the stock launcher.
4. **A 0.5.0 bisect state file** (no `dropped` field, state `testing`) resumes under 0.6.0 without error.
5. **The app's test restart:** if the phone returns with a different `device_key`, or does not return, the app stops the round and runs no further batch.

Each of these has a named test in the owning task below.

---

## Part 1: CLI (worktree `C:/Users/xht/Desktop/cleanyourphone-wave-b`, branch `feat/wave-b-any-phone`)

### Task B1: Package catalog loader, validator and names

**Files:**
- Create: `catalog/packages.json` (schema 1, ≥ 12 seed entries covering every field and risk)
- Modify: `tools/catalog.py`, `tools/extra.py` (`cmd_validate`), `pyproject.toml` only if `catalog/*.json` is not already covered
- Test: `tests/test_packages_catalog.py`

**Interfaces:**
- Produces:
  - `catalog.RISKS = ("low", "care", "expert")`;
  - `load_packages(path: Optional[Path] = None) -> Dict[str, Any]`;
  - `validate_packages(data, *, ads: Optional[Dict] = None, profile_list: Optional[List[Dict]] = None) -> List[str]`;
  - `name_for(package: str, lang: str = "en") -> str`, which reads ads.json, then packages.json, then a profile `name`, and otherwise returns the package id. It is cached per process.
  - `packages_for(data, brand: str, sdk: int) -> List[Dict]`, which keeps entries whose `brands` has `brand` or `"any"` and whose `min_sdk` ≤ `sdk`.
- `validate` prints `OK: N profile(s) valid.` unchanged, plus a second line `OK: catalog valid (N ads, M packages).` It exits 1 on any catalog error.

- [ ] **Step 1: Write failing tests:**
  - `test_valid_seed_passes`
  - `test_rejects_missing_es_text`
  - `test_rejects_duplicate_package`
  - `test_rejects_protected_package_at_any_risk` (use `com.android.updater`)
  - `test_rejects_role_capable_package` (`com.android.dialer`, `com.google.android.inputmethod.latin`)
  - `test_rejects_low_when_in_a_profile_never_list`
  - `test_rejects_low_when_another_entry_depends_on_it`
  - `test_rejects_unknown_brand_key_and_risk`
  - `test_rejects_no_source`
  - `test_name_for_order_ads_then_packages_then_package_id`
  - `test_packages_for_other_brand_only_any`
  - `test_packages_for_min_sdk`
  - `test_validate_command_reports_both_catalogs`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.** The role-capable set is `ROLE_CAPABLE` in `catalog.py`: known stock dialers, SMS apps, launchers and keyboards, each with a comment source. Move the wave A `bisect_search.Names` lookups to `catalog.name_for`, keeping `Names` as a thin wrapper so callers do not change.
- [ ] **Step 4: Run the focused tests, the full suite and `validate`.**
- [ ] **Step 5: Commit** `catalog: package catalog loader, validator and names`.

### Task B2: Catalog content (≥ 250 entries)

**Files:**
- Modify: `catalog/packages.json`
- Create: `scripts/seed_packages.py` (maintainer helper: lists profile `ask` packages with their `why`/`breaks`, which is a starting point only), `catalog/SOURCES.md` (how entries are sourced, the risk rules and CleanYourTV attribution if used)
- Test: `tests/test_packages_catalog.py` (add)

**Interfaces:**
- Consumes: B1's `validate_packages` and `RISKS`.

- [ ] **Step 1: Write failing tests:**
  - `test_catalog_has_at_least_250_entries`
  - `test_every_low_entry_has_a_non_profile_source_or_a_device_profile_source`: a `profiles/...` source counts only if that profile is `verification: device`.
  - `test_any_entries_are_not_vendor_frameworks`: no `any` entry whose package starts with a vendor prefix list (`com.miui.`, `com.xiaomi.`, `com.samsung.`, `com.sec.`, `com.oplus.`, `com.coloros.`, `com.heytap.`, `com.transsion.`, `com.huawei.`, `com.hihonor.`, `com.vivo.`, `com.motorola.`).
  - `test_shipped_catalog_validates`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Write the entries.**
  - Cover Google preloads, carrier apps, Facebook/Netflix/Amazon stubs, and each brand key's preloads: Xiaomi, Samsung, Oplus, Transsion, Huawei/Honor, Vivo and Motorola.
  - Every sentence is new and plain; `breaks` says what the person loses.
  - When unsure, choose `care`.
- [ ] **Step 4: Run the focused tests, the full suite and `validate`.**
- [ ] **Step 5: Commit** `catalog: write the cross-device package catalog`.

### Task B3: `cleanyourphone common`

**Files:**
- Create: `tools/common.py`
- Modify: `tools/phone.py` (subcommand registration, help, CLAUDE.md map line)
- Test: `tests/test_common.py`

**Interfaces:**
- Consumes: B1 `packages_for`, `name_for`; `adb.package_set`, `adb.role_holders`, `adb.read_default_ime`, `catalog.brand_key`, `profiles` match for `never`, `bisect_search` kept items (`FOUND_REASON`), and the journal.
- Produces:
  - `common.rows(serial: str, *, include_all: bool) -> Dict[str, Any]`, returning the JSON below;
  - `cmd_common(args) -> int`.
- `common --json [--all] [--lang en|es]` prints:

```
{"brand": str, "sdk": int, "tested_android": bool,
 "rows": [{"package", "name": {en,es}, "what": {en,es}, "breaks": {en,es}, "risk", "alternative": {en,es}|null}]}
```

  - `tested_android` is `sdk >= 26`.
  - Rows are sorted by risk (low, care, expert), then by the English name.
- An unreadable role or keyboard exits 2 with `cannot read the current role holders or keyboard: <err>. Refusing to suggest changes.` A phone below SDK 23 exits 2 with the Android 5 text.

- [ ] **Step 1: Write failing tests:**
  - `test_lists_only_installed_enabled_low_rows`
  - `test_all_adds_care_and_expert`
  - `test_excludes_protected_role_holder_keyboard_never_kept_and_changed`: one test per exclusion, as subTests. "Changed" covers both disabled now and in the journal.
  - `test_role_holder_that_is_a_low_entry_is_not_listed` (Review Focus 2)
  - `test_other_brand_sees_only_any_rows` (Review Focus 1)
  - `test_unreadable_roles_exit_2`
  - `test_sdk_22_exits_2_with_android_5_text`
  - `test_tested_android_false_on_sdk_24`
  - `test_human_output_spanish_labels`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement**, reusing the wave A `ads` row filtering helpers where possible; do not duplicate the role filtering.
- [ ] **Step 4: Run the focused tests and the full suite.**
- [ ] **Step 5: Commit** `tools: common lists low-risk catalog apps for any phone`.

### Task B4: Catalog names in `plan`, `ads`, `bisect`, `report`

**Files:**
- Modify: `tools/phone.py` (`cmd_plan` human and JSON), `tools/extra.py` (`ads`, `report`), `tools/bisect_search.py`
- Test: `tests/test_names.py`

**Interfaces:**
- `plan --json` rows gain `"name": {en, es}` when a catalog entry exists (absent otherwise).
- Human `plan` shows `Name (package)`. `report` lists names next to packages.

- [ ] **Step 1: Write failing tests:**
  - `test_plan_json_has_catalog_name`
  - `test_plan_json_without_entry_has_no_name_key`
  - `test_bisect_labels_use_catalog_name`
  - `test_report_lists_names`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the focused tests and the full suite.**
- [ ] **Step 5: Commit** `tools: show catalog names in plan, ads, bisect and report`.

### Task B5: Android 6–7 writes, Android 5 read-only

**Files:**
- Modify: `tools/phone.py` (`guard_writable`, doctor warnings), `tools/reboot.py` (`different_phone`), `tools/adb.py` (`role_holders` legacy branch, `default_home_package`, any per-SDK fallback), `tools/checks.py` (Android line), `tools/connect_text.py` / `brand_text.py` only if a USB hint is needed
- Create: `tests/fixtures/aosp_api23/`, `api24/`, `api25/` (transcripts) with a `README.md` that cites the AOSP source file and tag for each command's output shape
- Test: `tests/test_old_android.py`

**Interfaces:**
- `guard_writable`:
  - SDK ≥ 23 passes the SDK check;
  - SDK 21–22 dies with the Android 5 text;
  - SDK < 21 dies with "older than Android 5".
- `verify` Android line:
  - PASS for SDK ≥ 26;
  - WARN with the Android 6–7 label for 23–25;
  - FAIL "read-only" below 23.
- `doctor` prints the Android 6–7 label on 23–25 and "use a USB cable" on SDK < 30.
- `reboot --wait` (tools/reboot.py) compares `adb.device_key` before and after; a different phone ends with `status: "different_phone"`, exit 2, "This is not the same phone. Connect the phone you were cleaning." (the app's test restart relies on it).

- [ ] **Step 1: Write failing tests:**
  - `test_sdk_23_24_25_may_disable_with_roles_read_legacy`: each SDK uses its fixture transcripts.
  - `test_sdk_23_unreadable_home_refuses_writes_and_common` (Review Focus 3)
  - `test_sdk_22_refuses_every_write_command`: subTests over `disable`, `enable`, `apply`, `silence`, `restore`, `reapply`, `import --apply`, `bisect start`.
  - `test_sdk_22_read_commands_still_work`: `doctor`, `probe`, `list`, `report`.
  - `test_verify_android_line_per_sdk`
  - `test_doctor_shows_untested_label_on_sdk_24`
  - `test_reboot_wait_reports_different_phone`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
  - Before writing a parser, confirm each legacy command against AOSP for android-6.0.1_r*, 7.0.0_r*, 7.1.2_r*, and cite it in the fixtures README.
  - On SDK 23, HOME must come from a command that exists there. If none is reliable, HOME is unreadable and writes refuse; that refusal is acceptable and must be documented.
  - Check that `disable-user --user 0`, `enable` and the backup listing exist on API 23 (`Pm.java`).
- [ ] **Step 4: Run the focused tests and the full suite.**
- [ ] **Step 5: Commit** `tools: Android 6-7 over USB, Android 5 read-only`.

### Task B6: Bisect `unsure` and `verify` during a search

**Files:**
- Modify: `tools/bisect_search.py` (`prune`, `view`, `describe`, `cmd_status`), `tools/checks.py` and/or `tools/phone.py` (`cmd_verify`)
- Test: `tests/test_bisect.py` (add)

**Interfaces:**
- New state `"unsure"`, which is not in `TERMINAL`. `bisect --json` view gains `"dropped": {kind, package, name} | null`.
- `bisect restart` behaves like `abort` (puts suspects back) and then `start` over the remaining suspects without the dropped one.
- `verify` does not count suspects that the search has turned back on (`in_progress(serial)["undone"]`) as turned on. It prints `NOTE: a search for what broke is in progress (cleanyourphone bisect status)`.

- [ ] **Step 1: Write failing tests:**
  - `test_suspect_dropped_mid_search_goes_unsure_not_found`: the dropped one is in the testing half.
  - `test_unsure_names_the_dropped_package`
  - `test_restart_puts_back_and_starts_without_dropped`
  - `test_wave_a_state_file_resumes` (Review Focus 4: a fixture with no `dropped`, state `testing`)
  - `test_verify_during_search_does_not_report_search_undone_as_turned_on`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the focused tests and the full suite.**
- [ ] **Step 5: Commit** `bisect: unsure instead of a wrong culprit; quiet verify during a search`.

### Task B7: New documented profiles (25–35)

**Files:**
- Create: `profiles/<brand>/<id>.json` for oppo, realme, vivo, tecno, infinix, honor and motorola. Add folders and `catalog._BRAND_ALIASES` keys where they are missing; the profile `brand` field follows existing style.
- Create: `docs/superpowers/notes/wave-b-profile-candidates.md`, the candidate table: model, why picked, dump URL or "no dump", and outcome.
- Modify: `profiles/README.md`, `docs/PROFILES.md` (regenerated by `python scripts/update_profile_docs.py`)
- Test: the existing catalog/profile tests, plus `tests/test_profiles_new_brands.py`

**Interfaces:**
- Consumes: `scripts/dump_inventory.py`, `scripts/batch_profiles.py` (existing method), and the B2 catalog for `why`/`breaks` wording.

- [ ] **Step 1: Write the failing test** `test_each_new_brand_has_a_documented_profile`. It covers the brands that got at least one profile, according to the candidate note; brands with no dump are listed as skipped in the note, not failed.
- [ ] **Step 2: Run it and see it fail.**
- [ ] **Step 3: Build the profiles.**
  - Pick 3–5 cheap, best-selling models per brand (Spain and Latin America), preferring Android 11–14 Android-Dumps (GitLab) dumps.
  - Every `ask` package must exist in that dump's `all_files.txt`.
  - Each profile has the dump README and `all_files.txt` as sources.
  - Profiles are `verification: documented`, with `tested: []`, `disable: []` and `auto_apply: false`.
  - Every protected and role package goes in `never`.
- [ ] **Step 4: Run `validate`, the full suite and `update_profile_docs.py`.**
- [ ] **Step 5: Commit** `profiles: documented profiles for Oppo, Realme, Vivo, Tecno, Infinix, Honor, Motorola`.

### Task B8: Skill, references, docs, version 0.6.0

**Files:**
- Modify: `SKILL.md` (Step 4: a third path in ≤ 6 lines), `references/triage.md` (Android 5–7), `docs/CLI.md` (`common`, `bisect restart`/`unsure`, `plan` names), README.md/README.es.md, CHANGELOG (`0.6.0 - Unreleased`), the version in `tools/phone.py` and `pyproject.toml`, CLAUDE.md/AGENTS.md maps
- Create: `references/common.md`
- Test: the existing skill-length/link tests

- [ ] **Step 1: Write failing tests** `test_skill_mentions_common_path` and `test_references_common_exists_and_is_linked`, plus a version test for `0.6.0`.
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Write the docs.**
  - `references/common.md` covers: present risk words with what breaks; nothing pre-ticked; batches of 5; the test restart after the first batch (`reboot --wait`, then check calls, SMS, camera and home screen); if something fails, `restore` or `bisect`; and the Android 6–7 label.
- [ ] **Step 4: Run the full suite and `validate`; check that SKILL.md is ≤ 250 lines.**
- [ ] **Step 5: Commit** `docs: common path, Android 5-7 notes, 0.6.0`.

---

## Part 2: App (worktree `C:/Users/xht/Desktop/cleanyourphone-app-wave-b`, branch `feat/wave-b-app` from `feat/wave-a-app`)

The controller creates the worktree before B9.

### Task B9: CLI client, models and support decision

**Files:**
- Modify: `src/cleanyourphone_app/services/cli.py`, `domain/models.py`, `domain/support.py`
- Test: `tests/test_cli.py`, `tests/test_models.py`, `tests/test_support.py`

**Interfaces:**
- `CliClient.common(include_all: bool = False) -> CommonData`;
- `CommonData(brand: str, sdk: int, tested_android: bool, rows: tuple[CommonRow, ...])`;
- `CommonRow(package, name: dict, what: dict, breaks: dict, risk: str, alternative: dict | None)`;
- `support.WAVE_B_MIN_CLI = (0, 6, 0)` and `cli_supports_wave_b(text) -> bool`;
- `decide_support(probe, *, wave_a=True, wave_b=False)`:
  - with `wave_b`, SDK 23–25 is allowed with `untested_android=True` on `SupportedDecision`;
  - SDK < 23 gives `reason="android_read_only"`;
  - a phone without a profile gives `reason="no_profile"`, which offers both the ads and common paths;
  - with `wave_b=False`, everything is exactly as in 0.4.0.
- Parse the bisect view's `state: "unsure"` and `dropped`.

- [ ] **Step 1: Write failing tests:**
  - `test_common_parses_rows`
  - `test_common_rejects_unknown_risk`
  - `test_wave_b_version_gate_numeric`
  - `test_decide_support_sdk_24_untested_with_wave_b`
  - `test_decide_support_sdk_22_read_only`
  - `test_decide_support_old_sidecar_is_0_4_0`
  - `test_bisect_unsure_parses`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the full suite.**
- [ ] **Step 5: Commit** `cli: common, wave B gate and support decisions`.

### Task B10: "Limpiar apps comunes" page, the test restart and the failure path

**Files:**
- Create: `src/cleanyourphone_app/ui/pages/common_review.py`, `ui/pages/restart_check.py`
- Modify: `ui/pages/check.py` (the third choice), `domain/apply.py` (run the common round: first batch, then the restart check, then the rest), `ui/pages/apply.py`, `ui/pages/done.py`, `main_window.py`, i18n en/es
- Test: `tests/test_ui_common.py`, `tests/test_apply.py`

**Interfaces:**
- The checklist from `CommonData` shows the name, what it does and what breaks in the UI language. Nothing is pre-ticked. A row shows its risk word.
- After the first batch, `cli.reboot_wait()` runs. On `status == "ok"` (the CLI already checks that it is the same phone; `different_phone` is a failure status), the app shows the restart check: "Comprueba llamadas, SMS, cámara y pantalla de inicio" with the buttons "Todo bien" and "Algo falla". "Todo bien" runs the remaining batches; "Algo falla" offers Undo and the bisect wizard.
- On any other status, or a changed key, the round stops with the plain reason and offers Reconnect/Undo. No further batch runs.
- Done counts only packages that are really disabled now.

- [ ] **Step 1: Write failing tests:**
  - `test_common_choice_only_with_wave_b`
  - `test_nothing_pre_ticked`
  - `test_restart_check_after_first_batch`
  - `test_all_good_runs_the_rest`
  - `test_something_broke_offers_undo_and_bisect`
  - `test_restart_failure_stops_the_round` (Review Focus 5: the statuses `timeout`, `unauthorized`, `wifi_dropped` and `different_phone`)
  - `test_changed_device_key_stops_the_round` (Review Focus 5)
  - `test_done_counts_true`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.** All writes hold `PhoneWriteLock`, as in wave A.
- [ ] **Step 4: Run the full suite.**
- [ ] **Step 5: Commit** `app: clean common apps with a test restart`.

### Task B11: Catalog names and Spanish details from the bundled catalog

**Files:**
- Modify: `src/cleanyourphone_app/i18n/packages.py` (`PackageCatalog` loads `resources/catalog/packages.json` and `ads.json` first, with its own entries as a fallback), `domain/names.py`, `ui/app.py` (pass the path), `scripts/check_package_catalog.py` (a catalog entry satisfies the check)
- Test: `tests/test_packages.py`, `tests/test_names.py`, `tests/test_check_package_catalog.py`

- [ ] **Step 1: Write failing tests:**
  - `test_catalog_entry_wins_over_builtin`
  - `test_missing_catalog_falls_back`
  - `test_check_script_accepts_catalog_entry`
  - `test_labels_use_catalog_name_es`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the full suite.**
- [ ] **Step 5: Commit** `app: names and Spanish details from the CLI catalog`.

### Task B12: Android 6–7 and Android 5 in the app; version 0.5.0

**Files:**
- Modify: `ui/pages/connect.py` (hide the QR tab when the last probe or the person says Android < 11; the USB tab is the default), `ui/pages/check.py` (one-time acknowledgement of the Android 6–7 label), `ui/pages/blocked.py` (`android_read_only` text and a "Ver informe" button that runs `report`), `version.py`, `scripts/build-app.ps1` (installer name 0.5.0), `packaging/installer.iss`, README en/es, i18n
- Test: `tests/test_ui_check.py`, `tests/test_ui_blocked.py`, `tests/test_packaging.py`

- [ ] **Step 1: Write failing tests:**
  - `test_android_6_7_needs_acknowledgement`
  - `test_android_5_shows_read_only_and_report`
  - `test_app_version_0_5_0`
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the full suite.**
- [ ] **Step 5: Commit** `app: Android 6-7 and 5, version 0.5.0`.
