# Wave A: safety and ads — design

Date: 2026-11-29

Status: approved in conversation (approach and outline); this document is the full design.

Scope: wave A of the agreed roadmap (0 app QR → **A safety + ads** → B any phone → C speed/battery
→ D community → E reach). Builds on the `connect` work (branch `feat/easy-connect-guided-skill`,
CLI 0.4.0, not yet released). Research behind it: `C:/Users/xht/Desktop/reports/Mejoras para
CleanYourPhone.md` (proposals 1, 2, 3, 4, 6, 7).

## Intent and why

People keep old or cheap phones because new ones are too expensive. What they notice most is ads
and notification spam (Xiaomi GetApps, Mi Browser, Mi Video, MSA; Transsion HiOS; carrier stores),
not megabytes. Other debloat tools have bricked phones with "Recommended" lists (52 UAD-ng
bootloop issues, many on Samsung and Xiaomi). So wave A makes the tool **safer first**, then gives
everyone, on **any** phone, a low-risk "remove ads and spam" path, a way to find what broke, and a
way to survive OS updates.

## Goals

1. The protected list refuses every package family known to have bricked phones in comparable
   tools, each entry tied to a source.
2. `cleanyourphone ads` finds the ad/spam sources installed on this phone and explains, in plain
   en/es words, what each is, what breaks, and the in-phone switch that turns the ads off.
3. A "Only ads and spam" path the skill and the app can run on any supported phone, with or without
   a device profile, as one checklist the person confirms.
4. A new reversible change, **silence**: revoke notifications for apps the person wants to keep.
5. Brand-specific connection/permission hints in plain words (Xiaomi, Oppo/Realme/OnePlus).
6. "Something doesn't work": a guided search that finds the one disabled package causing a problem.
7. After an OS update or a reset: detect re-enabled packages and re-apply them safely; export and
   import a selection.
8. The Windows app offers all of the above, including "Quitar anuncios" on phones without a profile.

## Non-goals

- The full cross-device catalog of all packages (wave B). The ads catalog is its first slice and
  must use a schema wave B can extend.
- Speed/battery tune-ups (wave C), community bench (wave D), signing/distribution (wave E).
- Changing OEM ad settings with `settings put`: no documented keys exist; we guide the person to
  the switch and can open the right screen.
- Uninstalling, `pm hide`, `pm suspend`, root, Shizuku.

## Anti-goals

- A "Recommended" label or any wording that implies a list is safe for every phone.
- Copying GPL/AGPL lists (UAD-ng GPL-3.0, android-debloat-list AGPL-3.0). The catalog is written
  from scratch from this project's own profiles (MIT) and primary sources.
- Any change that the undo (`restore`) cannot reverse.
- Fake screenshots. Only real captures from a connected phone, or text steps.
- Silencing or disabling a dialer, SMS app, launcher, keyboard, or anything on the protected list.

## Constraints

- `tools/` stdlib only; Python 3.10+; Windows/macOS/Linux; tests with the fake transport.
- All existing guards apply to every new write path: backup for the current fingerprint, protected
  list, role holders, ≤5 per batch, verify after each batch, rollback on failure, journal.
- State is keyed by the stable device key (Task 7b of the connect work: `adb.device_key`).
- Data files ship in the wheel/sdist like `profiles/` (`share/cleanyourphone/catalog/`).
- `--json` on every new read command; stable codes, English text; the app and agent translate.
- SKILL.md keeps its 7-step shape and ≤ 250 lines; detail goes to `references/`.

## Approaches considered

- **A. CLI first (chosen).** Every feature is a CLI command with data files and `--json`; the
  skill and the app both call it. One place for the safety rules.
- **B. Skill text only.** The agent improvises each feature; the app gains nothing; behaviour varies
  per agent.
- **C. App only.** Duplicates the guards in the app, which breaks the app invariant that the CLI is
  the only write path; the skill gains nothing.

The maintainer approved A.

## Design

### 1. Protected list expansion (`tools/protected.py`)

Add, each with a reason string and a comment naming its source (UAD-ng issue number, XDA thread,
vendor doc, or a profile dump in `profiles/`):

- Exact: `com.xiaomi.finddevice`, `com.miui.core`, `com.android.location.fused`,
  `com.google.android.verifier` (if present in any dump), `com.samsung.android.settingshelper`,
  `com.samsung.android.ese`, `com.oplus.exsystemservice`, `com.zte.linkspeedup`.
- Prefixes: `com.samsung.android.timezone`, `com.android.timezone`, `com.google.android.timezone`,
  `com.android.uwb`, `com.google.android.uwb`, `com.android.overlay.`, `com.google.android.networkstack.tethering`
  (already covered by the networkstack prefix; keep one test proving it).
- New **suffix** rule (`SUFFIXES`, checked in `reason()`): `.resources` (resource/overlay APKs such
  as `com.android.uwb.resources`, `com.android.connectivity.resources`).
- OTA/firmware updaters move from "ask, prefer keeping" to **protected**: `com.android.updater`
  (Xiaomi), `com.wssyncmldm` and `com.sec.android.soagent` (Samsung), `com.motorola.ccc.ota`,
  `com.huawei.android.hwouc`, and the Oppo/OnePlus/Realme updater package(s) confirmed in the
  dumps. A phone that cannot update is less safe than one with a few extra apps.
- Rule for the builder: an entry is added only if the package name appears in at least one profile
  dump/`ask`/`never` list in `profiles/` or in a cited primary source; otherwise it is left out and
  listed in the PR.
- Consequence: any profile whose `disable` or `ask` list contains a newly protected package moves it
  to `never` (with `why` updated); `python tools/phone.py validate` must pass, and
  `python scripts/update_profile_docs.py` regenerates the profile docs. The PR lists every profile
  touched.

### 2. Ads catalog (`catalog/ads.json`)

A new top-level data directory `catalog/` (wave B adds `catalog/packages.json` beside it).

```json
{
  "schema": 1,
  "entries": [
    {
      "package": "com.miui.msa.global",
      "brands": ["xiaomi"],
      "kind": "ads",
      "name": {"en": "MIUI System Ads (MSA)", "es": "Anuncios del sistema MIUI (MSA)"},
      "what": {"en": "...", "es": "..."},
      "breaks": {"en": "...", "es": "..."},
      "default": "disable",
      "sources": ["profiles/xiaomi/...json", "https://..."]
    }
  ],
  "guides": [
    {
      "brand": "xiaomi",
      "title": {"en": "...", "es": "..."},
      "steps": {"en": ["..."], "es": ["..."]},
      "open": [{"package": "com.miui.msa.global", "screen": "app"}]
    }
  ]
}
```

- `kind`: `ads` | `recommendations` | `notification_spam` | `store` | `preload_stub`
  (e.g. Facebook `appmanager`/`services`/`system` stubs).
- `default`: `disable` (person unlikely to use it) or `silence` (an app people often use, such as
  an OEM browser, gallery or music app, where only the notifications are the problem).
- Coverage target: Xiaomi/Redmi/POCO, Samsung, Oppo/Realme/OnePlus, Motorola, Transsion
  (Tecno/Infinix/itel), Huawei/Honor, vivo, plus cross-brand preload stubs and carrier stores.
  Only entries with a source. Spanish uses neutral Spanish (Spain and Latin America).
- `guides`: the in-phone switches per brand (Xiaomi "Recomendaciones personalizadas" in MSA and the
  "Recibir recomendaciones" switch inside Mi apps; Samsung "Servicio de personalización"/Customization
  Service; Realme/Oppo "Obtener recomendaciones"; Transsion HiOS/XOS feeds), as numbered steps.
- `tests/test_catalog.py` validates the schema: both languages, no protected package, valid package
  names, at least one source per entry, no duplicate package, every `guides[].open[].package` is in
  `entries`.
- Packaging: `pyproject.toml` data-files `share/cleanyourphone/catalog = ["catalog/*.json"]`; a
  source checkout reads `catalog/` at the repo root (same pattern as `profiles/`).

### 3. `cleanyourphone ads` and the "Only ads and spam" path

```text
cleanyourphone ads [--lang en|es] [--json]      # what ad/spam sources this phone has
cleanyourphone ads open <package> [--notifications]   # open that app's info or notification screen on the phone
```

- `ads` intersects the catalog with the enabled packages on the phone, drops protected packages and
  current role holders (DIALER, SMS, HOME, IME; also the default browser when it is the only
  browser — warn instead of offering), and prints rows: package, name, what, breaks, suggested
  action (`disable`/`silence`), and the brand guides for this phone's brand. JSON:
  `{"rows": [...], "guides": [...], "brand": "...", "sdk": N, "silence_supported": bool}`.
- `ads open`: `am start -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:<pkg>`, or with
  `--notifications` `am start -a android.settings.APP_NOTIFICATION_SETTINGS --es
  android.provider.extra.APP_PACKAGE <pkg>` (Android 8+). Package name validated with
  `adb.valid_package`. Read-only for state; it only opens a screen.
- The skill's Step 5 offers this first, in plain words: "If you are not sure what to remove, we can
  remove only the ads and spam" — one checklist, the person unticks what they use; then Step 6
  applies `disable` for `disable` rows and `silence` for `silence` rows, ≤5 per batch, verify after
  each. Works with or without a device profile; it is a checklist, never an auto-apply.

### 4. Silence (`cleanyourphone silence` / `unsilence`)

- Android 13+ (SDK ≥ 33): `pm revoke <pkg> android.permission.POST_NOTIFICATIONS`; undo
  `pm grant <pkg> android.permission.POST_NOTIFICATIONS`.
- SDK < 33: no permission to revoke. Print code `silence_unsupported` with the next step: run
  `ads open <pkg> --notifications` and let the person switch notifications off; nothing is recorded.
- Guards identical to `disable`: backup for the current fingerprint, protected list, role holders
  (never silence the dialer, SMS app, launcher, keyboard, clock/alarm role if present), ≤5 per call.
  Verify after the batch: the permission state is read back with `dumpsys package <pkg>`
  (`POST_NOTIFICATIONS: granted=false`).
- Journal: `applied.json` per device gains `"silenced": {pkg: {"at", "why"}}`. `restore` re-grants
  every silenced package and then re-enables disabled ones; `restore --dry-run` lists both;
  `report` lists both.
- Xiaomi: `pm grant/revoke` can need "USB debugging (Security settings)"; a `SecurityException`
  maps to the brand hint in §5.

### 5. Brand hints

A small data module (`tools/brand_text.py`, en/es like `connect_text.py`) and a function
`brand_hints(probe) -> list[{code, message, next}]`:

- `xiaomi_security_settings`: brand Xiaomi/Redmi/POCO and `getprop persist.security.adbinput` is not
  `1` → "Turn on 'USB debugging (Security settings)' in Developer options; some phones ask you to
  sign in to a Mi account and insert a SIM." Shown by `doctor` and attached to any
  `SecurityException` from `disable`/`silence` on those brands.
- `oplus_permission_monitoring`: brand Oppo/Realme/OnePlus (ColorOS/OxygenOS) → "If a change is
  refused, turn off 'Disable permission monitoring' in Developer options." Shown on refusal (no
  reliable prop to read; the builder may add one if a primary source documents it).
- `qr_needs_android_11`: already handled by `connect`; listed for completeness.
- `connect --json` `connected` event gains `hints: [...]` from `brand_hints`.

### 6. Something doesn't work (`cleanyourphone bisect`)

A guided search over the packages this tool disabled (journal), for agents and the app:

```text
cleanyourphone bisect start [--last-session]  # suspects = journal packages (or only the last session's)
cleanyourphone bisect fixed                    # the person says the problem is gone
cleanyourphone bisect still-broken             # the person says it still happens
cleanyourphone bisect status [--json]
cleanyourphone bisect abort                    # put everything back as before the search
```

- State `~/.cleanyourphone/bisect.json`, keyed by the stable device key.
- Each step re-enables half of the remaining suspects (others stay disabled) and tells the agent to
  ask the person to test; `fixed` narrows to the re-enabled half, `still-broken` to the other half
  (re-disabling what is no longer suspect through the normal guards). When one package remains, it
  stays enabled, is removed from the journal with a note `"kept": "found by bisect"`, every other
  suspect is disabled again, and the result names the package in plain words (catalog/profile name
  when known).
- Every enable/disable goes through the existing guarded functions and `verify`; the number of steps
  is ⌈log2 n⌉ and is printed up front ("about 3 tests").
- If the problem persists with every suspect enabled: result `not_caused_by_cleanyourphone`, and
  everything is put back.
- Skill guidance (Step 6/7): with more than 10 packages selected, reboot and verify after the first
  10, then continue.

### 7. After an update or a reset

```text
cleanyourphone recheck [--json]           # journal packages that are enabled again
cleanyourphone reapply [--yes]            # disable them again, through every guard
cleanyourphone export [--out FILE]        # selection to a JSON file
cleanyourphone import FILE [--json]       # plan for this phone from a selection; never applies
```

- `recheck` compares the journal (`packages` and `silenced`) with the phone; JSON
  `{"reenabled": [...], "unsilenced": [...], "fingerprint_changed": bool}`. `doctor` prints a line
  when anything was re-enabled.
- `reapply` requires a backup for the **current** fingerprint (an OTA changes it), re-checks the
  protected list (a newer CLI may now protect it) and roles, applies in ≤5 batches with verify, and
  updates the journal. Without `--yes` it is a dry run.
- `export` writes `{"format": "cleanyourphone-selection/1", "brand", "model", "android",
  "packages": [{"package", "why"}], "silenced": [{"package", "why"}]}` — no serial, no fingerprint,
  no device key.
- `import` reads that file and prints plan rows for this phone (installed, not protected, not a role
  holder); the person approves and the normal `disable`/`silence` commands apply them.

### 8. Skill and references

- Step 3 shows brand hints from `doctor`. Step 5 offers "Only ads and spam" first. Step 6 mentions
  `silence` and the 10-package reboot. Step 7 adds "if something stops working later → bisect" and
  "after a system update → recheck/reapply".
- `references/ads.md` (new): ad sources and guides, how to relay `ads` output, `ads open`.
- `references/recovery.md`: bisect flow. `references/triage.md`: protected additions and the
  updater rule.
- SKILL.md stays ≤ 250 lines.

### 9. App (cleanyourphone-app)

- **Support decision:** a supported phone (not TV, not managed, one user, SDK ≥ 26) with no device or
  documented profile is no longer blocked: it gets the **ads path**. The profile paths stay as they
  are and also offer the ads path.
- **Ads path:** Check → Backup → **Review ads** (rows from `ads --json`: friendly name, what, breaks;
  `disable` rows ticked, `silence` rows ticked with a "Silenciar" label; untick to keep) → Apply
  (`disable`/`silence` batches of ≤5, verify) → Done.
- **Guides screen:** the brand guides from `ads --json`, with "Abrir en el móvil" buttons
  (`ads open`) next to each step that has an `open` entry; real screenshots shown when the app
  bundles them for that brand.
- **Check page:** brand hints.
- **Done page:** "Algo no funciona" → bisect wizard (one question per screen: "¿Sigue fallando?
  Sí / No, ya funciona"); "Guardar mi selección" (`export`) and "Cargar una selección" (`import`).
- **On launch:** if a journal exists for the connected phone and `recheck` finds re-enabled apps,
  a banner "El sistema volvió a activar N apps" → "Volver a desactivar" (`reapply --yes` after a
  fresh backup).
- i18n en/es for every new string and every new event/result code.
- The app pins the CLI tag that contains wave A.

### 10. Screenshots

Real captures only, taken during the maintainer's device test with `adb exec-out screencap -p` on
the settings screens of their own phones (no notification shade, no personal data; reviewed before
committing), stored in `docs/images/ads/<brand>-<step>.png` and bundled by the app. Brands without
a capture use text steps.

### 11. Baselines and undo rules (from the builder check)

- **Backups record notification state.** `backup` also stores, per package, whether
  `POST_NOTIFICATIONS` is granted (one `dumpsys package` read; SDK ≥ 33 only). `silence` records a
  package only if the permission was granted before; `restore` grants back only those.
  `restore --from-backup` proposes re-granting packages the backup shows as granted and the phone
  shows as denied, and asks before applying (`--yes`), like it does for packages today.
- **Re-disabling a package this tool already changed.** `disable_one` today skips a package that the
  newest backup shows as already disabled. A package that is in the journal (we disabled it, the
  journal entry records that it was enabled before) may be disabled again by `bisect` and
  `reapply` using its journal entry as the baseline. Backups also record `journal_disabled` (the
  packages this tool had disabled at backup time), so `restore --from-backup` treats them as ours
  and still offers to enable them. A package that is not in the journal keeps today's rule.
- **Packages that became protected.** `recheck` and `doctor` report journal packages that are now
  protected (`protected_now`), e.g. an OTA updater disabled with an older version, and offer to
  enable them (`cleanyourphone enable <pkg>`); never automatic. The app shows the same as a banner
  with "Volver a activar".
- **Bisect covers both kinds of change.** A suspect is `(kind, package)` with `kind` `disabled` or
  `silenced`; testing a silenced suspect means granting the permission back, and the result says
  which kind it was. `--last-session` groups journal entries by their `backup` timestamp.
- **Silence rows on Android 8–12 in the app** are shown unticked as "Abrir en el móvil" steps
  (`ads open --notifications`), not as journaled changes; the Done page lists them as "you turned
  these off yourself" and the undo preview does not claim them.
- **`ads` also drops** packages that the phone's matching profile marks `never`.
- **Shipping:** wave A is stacked on `feat/easy-connect-guided-skill` (branch
  `feat/wave-a-safety-ads`). Each wave ships after its device test: the connect work as CLI 0.4.0,
  wave A as 0.5.0; tags and PyPI only after the maintainer's go-ahead. The app pins 0.5.0 once it
  exists; until then app tests use the fake sidecar and a source checkout.

## Testing and verification

- Unit tests (fake transport) for: every new protected entry and the suffix rule; catalog schema;
  `ads` filtering (protected, roles, disabled, not installed); `ads open` argv; silence on SDK 33
  and 32, verify read-back, journal, restore order; brand hints from props; bisect with 1, 2, 5 and
  8 suspects (each answer path, abort, not-caused-by-us), state per device key; recheck/reapply
  (fingerprint changed requires a new backup; newly protected package skipped); export has no
  identifiers; import filters.
- Profile validation and regenerated profile docs after the protected changes.
- Device gate (maintainer, Android 11 and Android 16 phones): `ads` on both; `ads open` both
  screens; `silence`/`unsilence` on Android 16 (and `silence_unsupported` on 11); a 3-package
  bisect with harmless packages; `recheck` after manually re-enabling one package; screenshots.

## Calls made in this design (for review)

- OTA updaters become protected (previously "ask, prefer keeping").
- Overlays (`com.android.overlay.`) and `*.resources` become protected families.
- Silence uses the Android 13+ notification permission only; older phones get the screen opened.
- The app stops blocking phones without a profile and offers the ads path instead.
- Bisect re-enables halves of the journal set; the culprit stays enabled and is noted in the journal.
- `export` carries no device identifiers; `import` never applies by itself.
- Catalog lives in `catalog/` as JSON with en/es text, written from scratch.
- Backups record notification state and the packages this tool had disabled (§11).
- A journal package may be disabled again using its journal entry as the baseline (§11).
- Journal packages that became protected are reported and offered for re-enabling, never automatic.
- Bisect covers disabled and silenced apps.
- Wave A ships as CLI 0.5.0, stacked on the 0.4.0 connect branch.

## Left to the builder

- The exact catalog entries and texts, within the coverage target and the "source required" rule.
- The Oppo/OnePlus/Realme updater package names and any prop for permission monitoring.
- The bisect state machine details, within the rules above.
- Command/output wording, within the plain-language rules.
- How the app lays out the new screens, following its existing page pattern and theme.
