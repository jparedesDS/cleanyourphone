# Wave B: any phone — design

Date: 2026-11-30

Status: approved in conversation (approach C and outline, "adelante"); this document is the full
design.

Scope: wave B of the agreed roadmap (0 app QR → A safety + ads → **B any phone** → C speed/battery
→ D community → E reach). Builds on wave A (branch `feat/wave-a-safety-ads`, CLI 0.5.0, not yet
released). Branch `feat/wave-b-any-phone`, CLI 0.6.0; app branch `feat/wave-b-app`, app 0.5.0.
Research: `C:/Users/xht/Desktop/reports/Mejoras para CleanYourPhone.md` (proposals 8 and 9).

## Intent and why

Many people keep old or cheap phones because new ones are too expensive, and those phones get slow
and full of preinstalled apps. Today only 5 of 157 profiles are device-tested; 151 are documented
(ask-only) and one is generic. Phones without a profile, which includes most Oppo, Realme, Vivo,
Tecno, Infinix, Honor and ZTE phones sold in Latin America, can only remove ads. Android 6 and 7
are refused outright. The maintainer wants any phone to be improved without the person getting
stuck, while never bricking it.

So wave B adds three things:
- a cross-device catalog with plain en/es names, risk in words and what breaks;
- a low-risk path for phones without a profile, built on that catalog;
- new documented profiles for the missing brands.

It also lets Android 6–7 disable packages over USB. Android 5 gets a read-only report.

## Goals

1. `catalog/packages.json`: an entry for each common preinstalled package. Each entry has:
   - a readable name;
   - what it does and what stops working (en/es);
   - a risk level in words;
   - what it depends on and what needs it;
   - an alternative;
   - at least one source.

   The text is written from scratch. The target size is 250–350 entries.
2. `cleanyourphone common [--json]` lists the catalog packages that are installed and enabled on
   this phone and are safe to offer.
3. A "common apps (low risk)" path that the skill and the app can run on any supported phone, with
   or without a profile:
   - only `risk: low` rows are shown;
   - each row is ticked by the person;
   - rows are applied in batches of at most 5 with verify;
   - there is one test restart after the first batch before the next batches.
4. 25–35 new `documented` profiles for the brands without one. The brands are Oppo, Realme, Vivo,
   Tecno, Infinix, Honor and Motorola (cheap, best-selling models; Android 11–14 dumps first).
   They are built from public firmware dumps by the same method as the existing 151.
5. Android 6–7 (SDK 23–25) can disable over USB, with role holders read by legacy commands; if any
   critical role cannot be read, nothing changes. Android 5 (SDK 21–22) gets a read-only report.
6. The two parked bisect cases are fixed:
   - a culprit that becomes unchangeable mid-search can produce a wrong "found";
   - `verify` warns during a search.
7. Names everywhere: `plan`, `ads`, `common`, Done and the app show catalog names instead of
   package ids when a catalog entry exists.
8. The Windows app offers the new path, catalog names, and the Android 6–7 / 5 behaviour, gated on
   sidecar ≥ 0.6.0.

## Non-goals

- Device-tested (`verification: device`) profiles for new brands: those need real phones (wave D,
  community bench). Never invent or promote one.
- Speed/battery (wave C), community bench and promotion (wave D), signing/distribution (wave E).
- Wi-Fi pairing on Android 6–10 (wireless debugging is Android 11+; `adb tcpip` needs a cable
  first anyway, so USB is the path).
- Translating the 8 other READMEs.

## Anti-goals

- A "Recommended" label, or any wording that implies a list is safe for every phone. Risk words
  are "low", "care" and "expert only", always with what breaks.
- Copying GPL/AGPL lists or descriptions (UAD-ng GPL-3.0, android-debloat-list AGPL-3.0, Canta
  LGPL). Facts (that a package exists, what component it declares) come from firmware dumps and
  vendor docs. Every sentence is our own. CleanYourTV (MIT) may be used with attribution.
- Offering anything on the protected list, a role holder, the keyboard, a never-list package, or a
  bisect-kept package.
- `uninstall`, `pm hide`, `pm suspend`, root. Android 5 stays read-only, never uninstall.
- Claiming that Android 6–7 support is tested when it is not (see Constraints).

## Constraints

- All wave A constraints still apply:
  - stdlib only, Python 3.10+, Windows/macOS/Linux, fake transport tests;
  - every write goes through the existing guards (backup for the current fingerprint, protected
    list, roles, ≤5 per batch, verify, rollback, journal keyed by `adb.device_key`);
  - `--json` on read commands, with stable codes and English text;
  - SKILL.md keeps its 7-step shape and ≤ 250 lines, with detail in `references/`.
- `catalog/packages.json` ships like `catalog/ads.json` (`share/cleanyourphone/catalog/`); the
  app bundles it through `CLEANYOURPHONE_CATALOG` (app commit d2e979d).
- The maintainer has Android 11 and 16 phones only. Android 6–7 support is proven by fake
  transport transcripts written from AOSP sources for API 23/24/25, not by a device. The CLI and
  app say so: "Android 6–7: not yet tested on a real phone". The text changes only when a community
  report confirms it (wave D).
- Wave B code must keep the 0.5.0 app working (old sidecar = no wave B features), as wave A did.

## Approaches considered

- **A. Low-risk list on any phone.** A catalog plus a low-risk path for phones without a profile.
  The risk is judged by the catalog, not by a test on that model. It is bounded by the protected
  list, Undo, the test restart and bisect.
- **B. Catalog for names only.** Phones without a profile stay ads-only. This is the safest
  option but barely helps those phones.
- **C. A plus new documented profiles for missing brands (chosen).** This is the most complete
  option and the most work. The maintainer chose C.

## Design

### 1. Cross-device catalog (`catalog/packages.json`)

The schema is shared in spirit with `ads.json`:

```json
{
  "schema": 1,
  "entries": [{
    "package": "com.example.app",
    "brands": ["any"],
    "name": {"en": "...", "es": "..."},
    "what": {"en": "...", "es": "..."},
    "breaks": {"en": "...", "es": "..."},
    "risk": "low",
    "depends_on": [],
    "needed_by": [],
    "alternative": {"en": "...", "es": "..."},
    "min_sdk": 23,
    "sources": ["profiles/...", "https://..."]
  }]
}
```

The fields follow these rules:

- **`risk`**: `low`, `care` or `expert`.
  - `low` means a typical person loses nothing they use, or loses only the app itself. Turning it
    back on fixes everything.
  - `care` means a feature they may use stops working, such as cloud backup, a theme store or a
    carrier service.
  - `expert` means it can break something non-obvious, such as a system component or a vendor
    framework.
- **`brands`**: uses the catalog brand keys from wave A (`catalog.BRANDS`, plus `any`).
- **`alternative`** is optional (null). `min_sdk` is optional.

`validate` runs `validate_packages` and fails on any of these:
- a schema error;
- a duplicate package;
- missing en/es text;
- no source;
- a package on the protected list or a known role-capable package (dialer, SMS, launcher,
  keyboard), at any risk;
- `low` for a package that is in any profile's `never` list or in another entry's `depends_on`;
- conflicting text with `ads.json`.

On that last check: the same package may appear in both files. It is then `low` here, and the
`ads.json` name wins for display.

Entries are seeded from the packages already in the 157 profiles (`ask` items with `why`/`breaks`,
MIT, ours). That seed is extended from firmware dumps of the new brands (section 3). Every `low`
entry needs either a profile source in which it was asked or disabled without a reported problem,
or a vendor/press source that describes the app. The tests enforce the size floor (≥ 250) and the
en/es parity.

Names: `catalog.name_for(package, lang)` reads `ads.json` first, then `packages.json`, then a
profile `name`, and otherwise returns the package id. `plan`, `ads`, `common`, `bisect` and
`report` use it, which replaces the wave A `bisect_search.Names` lookup.

### 2. `cleanyourphone common` and the low-risk path

`common [--json] [--all]` lists catalog entries that are installed and enabled on this phone.
It drops protected packages, role holders, the keyboard, never-list packages for the matched
profile, bisect-kept packages and packages already changed. Rows are sorted by risk, then name.

Without `--all`, only `low` rows are listed. `--all` adds `care` and `expert` rows for an agent,
which must ask about each.

The JSON contract:

```
{brand, sdk, tested_android: bool, rows[{package, name, what, breaks, risk, alternative}]}
```

`name`, `what`, `breaks` and `alternative` are `{en, es}`. `tested_android` is false on SDK
23–25.

The path:
1. `backup`.
2. The person ticks rows.
3. `disable` is applied in batches of ≤5, each followed by `verify`.
4. After the first batch, `reboot --wait` runs and the person checks calls, SMS, the camera and
   the home screen.
5. The remaining batches follow, then one final restart.

There is no new write command: the guards stay in `disable`.

The skill gets a third choice in Step 4, "common apps, low risk", next to the ads path and the
profile path. It follows `references/common.md`.

### 3. New documented profiles

Built by the existing method: `scripts/dump_inventory.py` over an Android-Dumps (GitLab) dump,
then hand-curated `why`/`breaks` (from the catalog), `verification: documented`, `tested: []`,
`disable: []`, `auto_apply: false`, and primary sources (dump README + `all_files.txt`).

The brands are Oppo, Realme, Vivo, Tecno, Infinix, Honor and Motorola, with 3–5 models each and
25–35 in total.

The choice of models:
- cheap, best-selling models in Spain and Latin America;
- Android 11–14 dumps first;
- if a model has no public dump, it gets no profile.

The builder records the candidate list and why each model was picked or skipped. Every `ask`
package must exist in the dump (existing catalog test). `profiles/README.md` and `docs/PROFILES.md`
are regenerated. New brand aliases are added where they are missing.

### 4. Android 6–7 and Android 5

- The `require_phone` gate becomes:
  - SDK ≥ 23 may change packages;
  - SDK 21–22 gets "Android 5: CleanYourPhone can only show a report on this phone; it cannot turn
    apps off without root". It exits 2 on every write command;
  - SDK < 21 is the same with "older than Android 5".
- On SDK 23–25, role holders are read without `cmd role`:
  - The dialer and SMS app come from `settings get secure dialer_default_application` /
    `sms_default_application`, and the keyboard from `default_input_method`.
  - HOME comes from `cmd package resolve-activity` on 24–25. On 23 it comes from a legacy read the
    builder verifies against AOSP 6.0 sources, for example parsing
    `dumpsys package preferred-activities` or `pm` output.
  - Each command and its output shape is cited to AOSP source for that API level.
  - Any unreadable role means refusal, as it is today.
- `disable-user --user 0`, `enable` and the backup listing commands are checked against AOSP for
  API 23–25. If one differs, there is a per-SDK fallback with a test.
- `doctor`, `connect` and `report`:
  - Android 6–10 get "use a USB cable"; `connect --qr` on a phone below 11 already fails with the
    QR-needs-11 hint.
  - SDK 23–25 adds the "not yet tested on a real phone" warning to `doctor` and to the `common` /
    `plan` output.
- Silence stays SDK ≥ 33 (wave A).

### 5. Bisect cases (parked in wave A)

1. **A suspect becomes unchangeable mid-search.** This happens when a suspect turns protected,
   becomes a role holder or is removed. The current half is no longer a clean test, so the search
   must not conclude "found" from a step that did not change what it said it changed. It moves to
   a new state, `unsure`, which names the dropped package and offers to restart the search without
   it. It never names an innocent package.
2. **`verify` during a search** no longer reports the packages that the search turned back on on
   purpose as "turned back on"; `recheck` already does this. It prints one line instead: "a search
   is in progress".

Both cases get tests with the fake transport.

### 6. Skill and references

- SKILL.md Step 4 gains the third path in ≤ 6 lines.
- A new `references/common.md` covers how to present risk words, the test restart and what to
  check after it.
- `references/triage.md` gains Android 5–7 notes.
- `docs/CLI.md` and the README (en/es) are updated, with a CHANGELOG entry for 0.6.0.
- SKILL.md stays ≤ 250 lines.

### 7. App (cleanyourphone-app, branch `feat/wave-b-app`, 0.5.0)

- Wave B is gated on sidecar ≥ 0.6.0; with an older sidecar, the app keeps the 0.4.0 behaviour.
- `decide_support`:
  - SDK 23–25 is allowed with a `tested_android=false` warning that needs one explicit
    acknowledgement;
  - SDK < 23 is blocked with the Android 5 text and a link to the report;
  - `ads_only` becomes `no_profile`, which offers both the ads path and the common path.
- A new choice, "Limpiar apps comunes (riesgo bajo)", opens a checklist from `common --json` with
  the name, what it does and what breaks, in Spanish or English. Nothing is pre-ticked. The
  existing apply page applies it, with a test-restart step after the first batch. The restart
  goes through `reboot --wait` and shows a "check calls, SMS, camera" screen with "Todo bien" /
  "Algo falla"; "Algo falla" offers Undo and the bisect wizard. Done shows true counts.
- The app's `PackageCatalog` (Spanish details) reads the bundled `packages.json` and `ads.json`
  first, with its own entries as a fallback. `scripts/check_package_catalog.py` also accepts a
  catalog entry.
- On Android 6–7 the app says "usa el cable USB" and hides the QR tab.

### 8. Screenshots

The rule is unchanged: real adb captures only, from the maintainer's phones. Wave B needs none.

### 9. Rules settled after the builder check

1. **What `low` means.** `low` is per entry and applies only to the entry's `brands`.
   - `common` offers an entry when its `brands` contains the phone's catalog brand key
     (`catalog.brand_key(probe)`), or when it is `any`.
   - A phone whose brand maps to `other` sees only `any` entries.
   - An `any` entry must be a cross-vendor preload, such as a Google app, a carrier app or
     Facebook/Netflix stubs. It must never be a vendor framework.
   - `min_sdk` filters too.
2. **What counts as evidence.** The evidence bar wins over the size floor.
   - The floor (≥ 250) counts entries at any risk.
   - A `documented` profile's `ask` proves that a package exists. It is not evidence that the
     package is safe.
   - A `low` entry needs both of these:
     - one source that describes it as an app or service the person can lose with no side effect
       (vendor or press page, or our `device` profile);
     - no `never`/`depends_on` hit.
   - `common` ships even if only a few dozen entries are `low`; an empty list says so plainly.
3. **What "already changed" means.** It covers both packages that are disabled now
   (`pm list packages -d`) and packages in the journal, disabled or silenced.
4. **Roles in `common`.** `common` reads role holders and the keyboard like `ads` does. If it
   cannot read them, it exits 2 with the same message as `ads` ("Refusing to suggest changes").
   This applies on every SDK.
5. **Bisect state across versions.** The state file gains optional fields only; `unsure` is a new
   `state` value.
   - A 0.5.0 state file loads and resumes under 0.6.0.
   - "Restart without it" works like `abort`: it puts the suspects back the way the person had
     them. It then starts a new search over the remaining suspects. Earlier halves are not reused.
6. **Getting the dumps.** The builder downloads the dumps (network is allowed in `scripts/`, never
   in `tools/`).
   - 25–35 is a target, not a test.
   - No test hard-codes the new profile count. The app's `ExpectedProfiles` parameter is updated at
     the pin.
7. **The test restart fails.** This covers a phone that does not come back, one that comes back
   unauthorized, and a Wi-Fi connection that drops.
   - The path shows the `reboot --wait` reason in plain words and stops the round; no more batches
     run.
   - It offers "Reconnect" and, once the phone is connected again, Undo.
   - If the device key differs after the restart, the app stops and asks for the original phone.
8. **The app is in scope.** It lives in its own repo and worktree (`cleanyourphone-app-wave-b`,
   from `feat/wave-a-app`). It gets its own plan section, after the CLI tasks, like wave A.

## Testing and verification

- **CLI:**
  - unit tests for `validate_packages`, `common` filtering (each exclusion), `name_for` order, the
    SDK gate per level, the legacy role reads per SDK (AOSP-derived transcripts) and the two bisect
    cases;
  - the full suite, plus `validate` with the new profile count.
- **App:** tests for gating by version, the common checklist, the test-restart screen, the
  Android 6–7 acknowledgement, the Android 5 block and the names.
- **Device test by the maintainer (Android 11 and 16):**
  - `common --lang es` and the low-risk path with 2–3 apps, including the test restart and Undo;
  - names in `plan` and `ads`;
  - the app's new choice on the test build.
- Android 6–7 has no device test (see Constraints).

## Calls made in this design (for review)

1. The risk levels are three words (low, care, expert), and the app shows only `low`.
2. There is one test restart, after the first batch only, then one final restart.
3. `ads.json` stays separate; names resolve `ads.json` first.
4. The new profiles are documented only, 25–35 of them, from Android-Dumps; no dump means no
   profile.
5. Android 6–7 ships labelled "not yet tested on a real phone".
6. A bisect step invalidated mid-search becomes `unsure` and is never concluded.
7. The CLI is 0.6.0 and the app 0.5.0, both gated by sidecar version like wave A.

## Left to the builder

- The exact entries and wording of the catalog, within the rules above.
- Which models to profile, with the candidate list recorded.
- The exact legacy commands for HOME on SDK 23, cited to AOSP.
- Module layout. `common` may live in `tools/common.py`; `validate_packages` goes in
  `tools/catalog.py`.
