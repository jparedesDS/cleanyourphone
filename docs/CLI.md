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
| `probe` | Prints model, Android, fingerprint, roles and profile matches. |
| `backup` | Saves package lists, roles, settings, IME, device policy and a redacted `getprop`. |
| `plan --profile ID` | Shows `DISABLE`, `ASK`, `BLOCKED`, `SKIP` and `MISSING` rows without changing anything. |
| `apply --profile ID --yes` | Applies a tested device profile's `disable` list in batches of five. |
| `wizard` | Guided flow: detect, choose profile, back up, review every package, then apply. |
| `disable PKG...` | Disables up to five reviewed packages. |
| `enable PKG...` | Re-enables packages. |
| `restore` | Re-enables everything this tool disabled and restores Private DNS. Use `--from-backup DIR` if the undo journal is lost. |
| `verify` | Checks dialer, SMS, Home, keyboard, Play and protected packages. |
| `dns providers` | List the built-in ad-blocking Private DNS presets. |
| `dns status` | Show the current Private DNS mode and specifier. |
| `dns set <preset\|hostname>` | Set a preset or a custom resolver; journaled and reversible. |
| `dns check` | Check an ad domain and a control domain; distinguishes blocked from offline. |
| `dns off`, `dns restore` | Return to opportunistic DNS or the exact recorded state. |
| `bench snapshot [--label before\|after]` | Save RAM, processes, package counts, animation/refresh and DNS state. |
| `bench compare BEFORE AFTER` | Compare two snapshots; writes a Markdown report. |
| `bench list` | List saved snapshots, newest first. |
| `battery`, `report` | Battery baselines and reporting helpers. |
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

## The wizard

```bash
cleanyourphone wizard
```

The wizard:

1. Refuses TVs, managed phones, multi-user phones and Android older than 8.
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

- The only state change is `pm disable-user --user 0`; the undo is `pm enable`.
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
