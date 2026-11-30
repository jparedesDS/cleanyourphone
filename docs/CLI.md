# CleanYourPhone CLI

`tools/phone.py` is the guardrail CLI. It talks to `adb`, never uninstalls a package, and can undo
every change. It has no third-party dependencies: Python 3.10+ and Android Platform-Tools are enough.

There are three ways to run it:

```bash
# Inside a clone (always works)
python tools/phone.py doctor

# Installed as a command
cleanyourphone doctor
cyp doctor

# Installed as a module
python -m cleanyourphone doctor
```

## Install the command

From PyPI with [pipx](https://pipx.pypa.io/):

```bash
pipx install cleanyourphone
cleanyourphone --version
```

Each GitHub release also attaches a wheel and an sdist. Install a pinned wheel with:

```bash
pipx install ./cleanyourphone-X.Y.Z-py3-none-any.whl
```

For development, install the checkout in editable mode:

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e .
cleanyourphone --version
```

The package installs two identical entry points: `cleanyourphone` and the short alias `cyp`.

## Where files live

| What | Source checkout | Installed command |
|---|---|---|
| Profiles | `profiles/` | `share/cleanyourphone/profiles/` inside the environment |
| Backups | `backup/` at the repo root | `~/.cleanyourphone/backup/` |
| Undo journal | `~/.cleanyourphone/` | `~/.cleanyourphone/` |
| Battery reports | `battery/` at the repo root | `~/.cleanyourphone/battery/` |

Override them with environment variables:

- `CLEANYOURPHONE_PROFILES`: profile directory.
- `CLEANYOURPHONE_BACKUP`: backup directory.
- `CLEANYOURPHONE_STATE`: undo-journal directory.
- `CLEANYOURPHONE_BATTERY`: battery-report directory.
- `CLEANYOURPHONE_BENCH`: benchmark snapshot directory.

## Commands

| Command | What it does |
|---|---|
| `connect --qr\|--usb\|--code` | Connects the phone and explains problems in plain words (0.4.0). See below. |
| `doctor` | Checks ADB, the phone, the backup and exact profile matches. |
| `probe` | Prints model, Android, fingerprint, roles and profile matches. With the global `--json` it also has `device_key`: a hash that identifies the physical phone (the same over USB and Wi-Fi), or `null` when a Wi-Fi phone cannot be identified. It never holds a raw serial number. `unlocked` is `true` once the owner has unlocked the phone since its last restart (`sys.user.0.ce_available`), `false` before, and `null` below Android 9 or when adb cannot read it. |
| `backup` | Saves package lists, roles, settings, IME, device policy and a redacted `getprop`. |
| `plan --profile ID` | Shows `DISABLE`, `ASK`, `BLOCKED`, `SKIP` and `MISSING` rows without changing anything. |
| `apply --profile ID --yes` | Applies a tested device profile's `disable` list in batches of five. |
| `wizard` | Guided flow: detect, choose profile, back up, review every package, then apply. |
| `ads [--lang en\|es] [--json]` | Lists the ad and spam sources on this phone from the built-in catalog, with what each is, what stops working and the suggested action (0.5.0). Changes nothing. |
| `common [--all] [--lang en\|es] [--json]` | Lists low-risk catalog apps (`catalog/packages.json`) that are installed and enabled on this phone, with what each is and what stops working (0.6.0). `--all` adds `care` and `expert` rows. Changes nothing. See below. |
| `ads open PKG [--notifications]` | Opens that app's info screen, or its notification screen, on the phone. Changes and records nothing. |
| `disable PKG...` | Disables up to five reviewed packages. |
| `enable PKG...` | Re-enables packages. |
| `silence PKG...` | Android 13+: turns off up to five apps' notifications (0.5.0). |
| `unsilence PKG...` | Turns their notifications back on. |
| `restore` | Re-enables everything this tool disabled, turns silenced notifications back on and restores Private DNS. Use `--from-backup DIR` if the undo journal is lost. |
| `bisect start\|fixed\|still-broken\|status\|abort\|restart` | Finds which change broke something, one test at a time (0.5.0; `restart` and the `unsure` state 0.6.0). See below. |
| `recheck [--json]` | After a system update: lists changes the phone undid and packages that are now protected. Reads only. |
| `reapply [--yes]` | Turns those changes on again through every guard. Dry run without `--yes`. |
| `export [--out FILE]` | Writes this phone's selection to a JSON file, with no serial, fingerprint or IP. |
| `import FILE [--json]` | Shows what a selection file would change on this phone. Never applies. |
| `verify` | Checks dialer, SMS, Home, keyboard, Play and protected packages. |
| `dns providers` | List the built-in ad-blocking Private DNS presets. |
| `dns status` | Show the current Private DNS mode and specifier. |
| `dns set <preset\|hostname>` | Set a preset or a custom resolver; journaled and reversible. |
| `dns check` | Check an ad domain and a control domain; distinguishes blocked from offline. |
| `dns off`, `dns restore` | Return to opportunistic DNS or the exact recorded state. |
| `bench snapshot [--label before\|after]` | Save RAM, processes, package counts, animation/refresh and DNS state. |
| `bench compare BEFORE AFTER` | Compare two snapshots; writes a Markdown report. |
| `bench list` | List saved snapshots, newest first. |
| `reboot --wait [--timeout SECONDS] [--unlock-timeout SECONDS]` | Restarts the phone once, waits for it (default 180 s), then for the first unlock (own 180 s) and runs `verify` (0.5.0). See below. |
| `battery`, `report` | Battery baselines and reporting helpers. `report` still writes a report (without backup or undo record, `"identified": false` in `--json`) when the phone cannot be identified over Wi-Fi. |
| `profiles`, `protected`, `validate` | Catalog, protected list and profile validation. |

Run `cleanyourphone --help` or `cleanyourphone <command> --help` for the full list.

## Connect

```bash
cleanyourphone connect --qr     # Android 11+: scan a QR code from Wireless debugging
cleanyourphone connect --usb    # cable: waits, then diagnoses what is wrong
echo <six digits> | cleanyourphone connect --code   # pairing-code fallback
```

`connect` never changes the phone, makes no network call of its own and never opens a listening
socket. Options: `--no-browser` (print the QR page path instead of opening it), `--lang en|es` (page
language), `--timeout SECONDS` (default 90), `--json` (one JSON event per line, for agents) and
`--serial SERIAL`. Exit codes: `0` connected, `2` it needs the person to do something (the `Next:`
line says what), `130` interrupted. Wi-Fi pairing needs Platform-Tools 31.0.0 or newer. The pairing
code is read from standard input and is never printed.

Without `--qr`, `--usb` or `--code`, `connect` in an interactive terminal asks which method; without
a terminal it stops with `choose_method`. A walkthrough for people is in [CONNECT.md](CONNECT.md).

`--serial` is a global option and goes before the command:
`cleanyourphone --serial <serial> doctor`.

## Ads and spam

```bash
cleanyourphone ads --lang es --json                      # rows and brand guides, texts in Spanish
cleanyourphone ads open com.miui.msa.global              # the app's info screen
cleanyourphone ads open com.xiaomi.mipicks --notifications   # its notification screen
```

`ads` intersects `catalog/ads.json` with the enabled packages and leaves out protected packages,
role holders (dialer, SMS, Home, emergency), the current keyboard, alarm apps (for silencing), the
profile's `never` list and anything `bisect` found to be needed. JSON:
`{"brand", "sdk", "silence_supported", "rows": [{"package", "kind", "action", "name", "what",
"breaks"}], "guides": [{"brand", "title", "steps", "open"}]}`. A row's `action` is `disable` or
`silence`; a brand store that is the only store (no Google Play enabled) is only offered for
`silence`. `ads` never applies anything: apply the approved rows with `disable` and `silence`.

## Common apps

```bash
cleanyourphone common --json            # low-risk rows
cleanyourphone common --json --all      # plus care and expert rows
cleanyourphone common --lang es         # texts in Spanish
```

`common` intersects `catalog/packages.json` (422 entries, each with a source and risk `low`, `care` or
`expert`) with the enabled packages for this phone's brand and Android version. The list may include
apps the person installed themselves (many brands preload apps as ordinary removable apps). It leaves out
protected packages, role holders (dialer, SMS, Home, emergency), the current keyboard, the matching
profile's `never` list, anything `bisect` found to be needed and anything already changed. Rows are
sorted by risk, then name. JSON: `{"brand", "sdk", "tested_android", "rows": [{"package", "name",
"what", "breaks", "risk", "alternative"}]}`; `name`, `what`, `breaks` and `alternative` are `{en, es}`.
`tested_android` is false on Android 6–7 (SDK 23–25): "Android 6–7: not yet tested on a real phone"
(Spanish: "Android 6–7: aún no probado en un móvil real"). Exit 2: Android 5 (read-only: "Android 5:
CleanYourPhone can only show a report on this phone; it cannot turn apps off without root."), or
roles that cannot be read. `common` never applies anything: apply the approved rows with `disable`,
at most five per batch, then `verify` and, after the first batch, `reboot --wait`
([references/common.md](../references/common.md)).

Android support: 6 and newer can change apps; 5 is read-only (only `doctor`, `probe`, `list` and
`report` work; `plan` and `common` exit 2); 6–7 are not yet tested on a real phone, and `plan`
shows that label (`plan --json`: `tested_android`). On Android 6 the Home app is read only from a
Home app chosen with "Always"; without one, `plan`, `common` and every change exit 2
([TROUBLESHOOTING](TROUBLESHOOTING.md)). Android 10–13 without `cmd role get-role-holders` use the older role reads; Android 10 and newer
with an unreadable role service, or 14 and newer without that command, refuse. `plan` and `report` JSON carry
`name` (`{en, es}`) when the catalog knows the package.

## Silence

`silence PKG...` runs `pm revoke <pkg> android.permission.POST_NOTIFICATIONS` on Android 13 or
newer (SDK 33+), with the same guards as `disable`: backup for the current build, protected list,
role holders and alarm apps, at most five per call, a read-back check and the undo journal. An app
that never asked to send notifications prints `SKIP <pkg>: nothing to silence`. `unsilence` runs
`pm grant`. On Android 12 or older it stops with `silence_unsupported` and points to
`ads open PKG --notifications`, where the person switches notifications off by hand (not recorded).

## Reboot

```bash
cleanyourphone reboot --wait                 # settle 15 s, sync, restart once, wait, then verify
cleanyourphone --json reboot --wait --timeout 240
```

It replaces raw `adb reboot`, `adb wait-for-device` and `getprop sys.boot_completed` polling, which
hang or time out in an agent's shell. It first waits 15 s so Android saves the disabled-app and
permission state (restarting at once can bring apps back); that pause is not counted in `--timeout`.
Every wait is bounded: the phone gets
`--timeout` (default 180 s) to boot, then the person gets `--unlock-timeout` (default 180 s, counted
from the moment the phone has booted) to unlock it, before `verify`; each adb call gets at most the time left; give the
shell command about two minutes more than `--timeout` plus `--unlock-timeout`. Exit `0`: restarted and `verify` passed;
`1`: restarted but a check failed (`verify_failed`); `2`: `offline`, `unauthorized` (unlock the
phone and accept the prompt), `wifi_dropped` (turn Wireless debugging on again and run
`cleanyourphone connect --qr`), `timeout`, `different_phone` (another phone came back after the restart: connect the one you were cleaning and run `cleanyourphone verify`), `disconnected` (the phone booted but dropped off USB during the unlock wait, or is offline: check the cable, unlock it, accept "Allow USB debugging" if it asks, then `cleanyourphone verify`; `unauthorized` if adb says so), or `locked`
(the phone booted, answers adb, but was not unlocked within `--unlock-timeout`: unlock it and run
`cleanyourphone verify`). On Android 9 and newer the command waits, within `--unlock-timeout`, for the
first unlock after the restart (`sys.user.0.ce_available`): until then the SMS app, for one,
cannot be read. It says once "Unlock the phone with your PIN, pattern or password." (`--lang es`:
"Desbloquea el móvil con tu PIN, patrón o contraseña."; with `--json` on stderr). Over Wi-Fi (an `IP:port` or mDNS serial) any end state
other than `device` is `wifi_dropped`, and the command stops early once the phone has been gone or
offline for 60 s. JSON: `{"status": "ok|verify_failed|offline|unauthorized|wifi_dropped|timeout|different_phone|disconnected|locked",
"message", "next", "checks": [{"check", "status", "detail"}]}`; `checks` is filled once the phone
is back (`ok`, `verify_failed`) and `next` is null for `ok`.
Without `--wait` it refuses and does nothing.

## Bisect

```bash
cleanyourphone bisect start [--last-session]   # suspects = the changes in the undo journal
cleanyourphone bisect fixed                    # the problem is gone in this test
cleanyourphone bisect still-broken             # it still happens
cleanyourphone bisect status [--json]          # resume: the current test and what to ask
cleanyourphone bisect abort                    # put everything back as before the search
cleanyourphone bisect restart                  # after `unsure`: put everything back, search again without the dropped app
```

Each test turns half of the remaining suspects back on through the normal guards and `verify`. The
search is saved per phone (`~/.cleanyourphone/bisect.json`) and survives a closed session. JSON:
`{"state": "idle|testing|unsure|found|not_caused|aborted", "testing", "remaining", "steps_left",
"culprit", "pending", "together", "dropped"}`. `steps_left` is a worst case ("up to N tests"). `pending` names the answer
to run again when a step was interrupted. `together` lists apps that only worked when undone
together. A found app stays on, leaves the journal with a `kept` note and is not offered again.
`restore` ends any search.

`unsure` (0.6.0) is not an end: a suspect can no longer be changed (removed, now protected, a role
holder or gone from the journal), so the earlier answers do not compare what they said. `dropped` is
`{"kind", "package", "name"}` for that app (`null` otherwise) and `culprit` stays `null`; `fixed` and
`still-broken` are refused. `bisect restart` puts every change back like `abort` and starts a new
search over the other suspects (nothing to restart in any other state: exit 2). While a search is
open, `verify` prints a note that one is in progress and does not report the apps the search turned
back on for a test as "re-enabled".

## After an update or a reset

```bash
cleanyourphone recheck --json        # {"reenabled", "unsilenced", "protected_now", "fingerprint_changed", "bisect_in_progress"}
cleanyourphone backup                # an update changes the build: back up again first
cleanyourphone reapply               # dry run; then: cleanyourphone reapply --yes
cleanyourphone export --out mine.json
cleanyourphone import mine.json --json   # plan rows for this phone; apply with disable / silence
```

`reapply` needs a backup for the current build, re-checks the protected list and roles, and skips
packages an update removed. `import` refuses files over 1 MB or in another format (exit 2) and lists
packages that are not installed, protected, role holders or kept on after `bisect` as blocked
(`"blocked": "kept on: found by bisect"`). While a `bisect` search is in progress, `recheck` does not
list the apps it undid for a test (`"bisect_in_progress": true`) and `reapply` refuses until the
search is finished or aborted.

## The wizard

```bash
cleanyourphone wizard
```

The wizard:

1. Refuses TVs, managed phones and multi-user phones; Android 5 is read-only and Android 6–7 are not yet tested on a real phone.
2. Finds exact profile matches and lets you choose when there is more than one.
3. Creates a backup before it shows any package.
4. Offers the tested `disable` list as one low-risk batch only when the build is in `tested`.
5. Asks for every user-facing package one by one, with `why` and `breaks`.
6. Re-checks role holders before every batch, verifies after each batch and rolls the batch back if
   verification fails.
7. Never uninstalls, never uses root and never touches the protected list.

On a documented profile, or on a device build that is not in `tested`, the wizard asks for every
package individually. It never turns an untested build into an automatic apply.

## Recovery

`restore` reads the exact undo journal at `~/.cleanyourphone/applied.json`. If that file is lost,
use the backup as the baseline:

```bash
cleanyourphone restore --from-backup ~/.cleanyourphone/backup/<timestamp>_<model>
```

It compares the backup's pre-session disabled list with the phone, refuses a backup from a different
build or phone, and changes nothing until you add `--yes`. It also restores the Private DNS state
saved in the backup. This is a reconstruction, not the exact journal, so review the list before
confirming.

## Safety

The CLI keeps the rules in [SKILL.md](../SKILL.md):

- The only state changes are `pm disable-user --user 0` (undo `pm enable`) and, on Android 13+,
  `pm revoke ... POST_NOTIFICATIONS` (undo `pm grant`).
- No uninstall, root, ROM, bootloader unlock, Magisk or Shizuku.
- Back up before the first change.
- Refuse protected packages and current dialer, SMS, Home or keyboard holders.
- Five packages per batch, then verify.
- `apply` only runs for a `device` profile whose build is listed in `tested`.

`wizard` uses the same `apply_rows` function as `apply`, so both paths share the batch, verification
and rollback rules.

## Remove the command

```bash
pipx uninstall cleanyourphone
```

Uninstalling the CLI does not re-enable anything on the phone. Run `cleanyourphone restore` first if
you want to undo the last session.
