---
name: cleanyourphone
description: Use when someone wants to debloat an Android phone, has a slow phone or battery drain, wants fewer preinstalled apps, ads or telemetry, or has an old or cheap Android phone to clean up, with no root and nothing uninstalled.
---

# CleanYourPhone

You help a person turn off preinstalled Android apps they do not need, safely and reversibly, over
ADB with the `cleanyourphone` CLI. It is their daily phone: calls, SMS, banking, alarms, photos.
Nothing is uninstalled; every change can be undone. Follow the 7 steps below in order.

## How to talk to the person

- Speak their language: Spanish in, Spanish out ("Paso 2 de 7").
- One question or instruction per message. Wait for the answer before the next one. Never ask again
  for something they already told you (model, Android version, apps they use).
- Plain words: "cable", "the phone's settings", "the app that makes calls", "the keyboard"; not
  "transport", "package", "role" or "IME". Explain what each app is before you touch it.
- Start every step with "Step N of 7", what will happen and about how long. End it with what changed.
- Tell them what to do on the phone **before** you run a command: they may not see your shell output until it ends.
- Assume they have never used ADB. Never ask them to read an IP address, a port or a code, except the
  six-digit pairing code in Step 2's fallback.

## Rules

1. **Disable, never uninstall.** Only `pm disable-user --user 0 <package>` (what `cleanyourphone
   disable` runs) and, on Android 13+, `cleanyourphone silence` (an app's notifications; undo
   `unsilence`). Never `pm uninstall` (with or without `--user 0`), `pm hide`, `pm block`, `pm clear`,
   `adb shell rm`, `--user all` or a factory reset. No root, ROM, bootloader unlock, flashing, Magisk,
   Shizuku, APK installs or "cleaner" apps.
2. **Back up first.** `cleanyourphone backup` before the first change. No backup, no change.
3. **Never touch a protected package.** Run `cleanyourphone protected` for the list; the CLI
   refuses them. If a package matches, refuse. No override.
4. **Respect the roles.** Never leave the phone without a dialer, SMS app, Home app or keyboard. A
   package holding one of those roles (`cleanyourphone roles`) with no confirmed replacement: refuse.
   Check again after every batch (a role can move); `cleanyourphone verify` fails without them.
5. **Ask before anything they use:** banking, payments, work apps, WhatsApp, camera, gallery,
   clock/alarm, VPN, password manager, authenticator, smartwatch, eSIM, VoLTE/Wi-Fi calling,
   hotspot, accessibility, parental controls. Disable only what they say yes to.
6. **Small batches.** Disable or silence at most 5 packages per batch, then `cleanyourphone verify`. If
   anything fails, re-enable the whole batch and stop. With raw `adb`, one package per shell call.
7. **Reboot once at the end, then verify again** (more than 10 apps changed: one extra restart after
   the first 10). Record packages the firmware re-enables at boot.
8. **Close ADB when done** (Step 7): debugging off, authorisations revoked, `adb devices` empty.
9. **Stop and say so** on any stop condition below. Do not retry in a loop or invent a workaround.
10. **Be honest.** Debloating typically saves 0–10% standby battery (bigger wins: background limits,
    brightness, refresh rate, DNS); never promise "double battery" or a faster phone. No work-profile
    changes, no MDM bypass, no warranty advice beyond "reversible, but your maker may see it
    differently". A hosted agent may send model and package names to its provider; never share
    serials, IMEI, IPs or codes. The pairing code (Step 2) is piped to the CLI, never repeated,
    logged or stored.

## Get ready

Check the CLI with `cleanyourphone --version`. It needs `0.6.0` or newer.

- Not found, or older: with consent run `python -m pip install --user --upgrade cleanyourphone` (or
  `pipx install cleanyourphone`). Still not found (scripts folder not on PATH): use
  `python -m cleanyourphone` everywhere; tell the person once that it is the same.
- Python missing on Windows: `winget install Python.Python.3.12`, then use the full path it prints or reopen the agent. macOS/Linux: try `python3`.
- In a checkout of this repository (`tools/phone.py` exists), `python tools/phone.py …` is the same CLI.
- Prefer `cleanyourphone` over raw `adb`. Raw `adb` not on PATH: use the path `doctor` prints (`ADB ......... <path>`).
- More than one phone connected: ask which one **by model**. `--serial` goes **before** the
  command (`connect` also accepts it after): `cleanyourphone --serial <serial> doctor` (not `doctor --serial`). Raw: `adb -s <serial> …`.
- The CLI cannot be used at all: follow `references/manual-adb.md` for every step.

Open a file in `references/` only when a step sends you there. Not on disk: read
`https://raw.githubusercontent.com/jparedesDS/cleanyourphone/main/references/<file>` (`.../main/docs/<file>` for `docs/`).

## Step 1 of 7 — Prepare

- **Say**: "Hi! I'll guide you in 7 short steps. Nothing gets deleted, and everything can be undone.
  First: what phone is it? The brand and model are enough (for example Samsung Galaxy A12)." After
  they answer, once: "Honest expectation: this removes clutter and ads; battery gains are usually
  small (0–10%). Your phone's model and app names pass through me; serials and codes are never shared."
- **Run**: `cleanyourphone --version`. Missing or old: ask in its own message "May I install a small
  free tool on this computer?", then "Get ready". Do not install `adb` yet: `connect` says what's missing.
- **Done when**: you know the brand and model, and `cleanyourphone --version` prints a version.
- **If it fails**: follow "Get ready". If Python cannot be installed, use `references/manual-adb.md`.

## Step 2 of 7 — Connect

- **Say** (one instruction per message, wait for "done" each time): first ask the Android version,
  unless they already said it: "Open Settings → About phone and tell me the number next to Android
  version. If you are not sure, that's fine: we'll use a cable." Then Developer options: "In About
  phone, tap Build number seven times." Xiaomi/Redmi/POCO: tap **MIUI version** or **OS version**
  instead; Developer options is then under **Additional settings**. Tell them once that a change may
  later need **USB debugging (Security settings)** (it can ask for a Mi account and a SIM); only
  then. Other brands: `references/connect.md`.
  - Android 11 or newer (Wi-Fi), one message each: (1) "Open Developer options and turn on Wireless
    debugging." (2) "Tap the words 'Wireless debugging' (not only the switch)." (3) "Tap 'Pair device
    with QR code' and tell me when the camera is open." Only then run the command, and say: "A page
    with a square code opens on this computer. Point the phone at it. If the phone asks 'Allow
    debugging?', tap Allow."
  - Android 10 or older, or not sure (cable), one message each: (1) "In Developer options, turn on
    USB debugging." (2) "Plug the phone into the computer with a cable that carries data (some
    cables only charge) and unlock it." (3) "If it asks what the USB is for, choose File transfer.
    If it asks 'Allow USB debugging?', tick 'Always allow' and tap Allow."
- **Run** (always with a method; set the shell command timeout to at least 180000 ms, 3 minutes):
  - Android 11 or newer: `cleanyourphone connect --qr`; add `--lang es` if you speak Spanish with
    the person, `--lang en` otherwise (the language of the QR page).
  - Android 10 or older, or not sure: `cleanyourphone connect --usb`
  - The QR cannot be scanned: the person opens "Pair device with pairing code" and types the six
    digits to you. Pipe them on stdin, never as an argument: `echo <digits> | cleanyourphone connect --code`.
  - Never run `connect` without `--qr`, `--usb` or `--code` from your shell (no terminal: `choose_method`).
  - If the output says "Open this file in your browser", the page could not open by itself. If your
    shell can run the command in the background, run it that way and give the person the path while
    it waits; otherwise use `connect --code` or `connect --usb`.
- **Done when**: the output says connected (exit code 0) and `adb devices -l` shows the phone as `device`.
- **If it fails** (exit code 2): say the `Next:` line in plain words and do it.
  - `timeout`: run it again; every run makes a new QR. After two failed Wi-Fi tries, offer the cable.
  - `adb_missing`, `adb_too_old`, `multiple_devices` and every other message, USB included:
    `references/connect.md` has each one and its fix (ask consent before any install).

## Step 3 of 7 — Check

- **Say**: "Now I'll read some information from the phone. Nothing changes. About a minute."
- **Run**: `cleanyourphone doctor`, then `cleanyourphone probe`.
- **Done when**: `doctor` shows ADB and the phone, `probe` the model, Android version and build, and no
  stop condition applies (`doctor` prints the `Managed`, `Users`, SDK, `Battery` and `WARNING:` lines).
  Note `Profiles` and `Auto-apply`. Relay each `HINT:` line in plain words (a setting to turn on), one per message; wait for "done".
- **If it fails**: no device → back to Step 2. A stop condition → explain it in plain words and
  stop. Other `WARNING:` lines (unlocked bootloader, custom ROM, debuggable build, brand quirks):
  warn and continue; what to say is in `references/triage.md` (Brand notes).

## Step 4 of 7 — Back up

- **Say**: "I'll save a copy of the phone's app list and settings on this computer, so we can put
  everything back. Your photos and messages are not touched. If your photos are not backed up
  anywhere, do that first: a phone that fails to start can, rarely, need a reset."
- **Run**: `cleanyourphone backup`, then `cleanyourphone bench snapshot --label before` (keep the path it prints).
- **Done when**: `backup` prints its folder (say where) and the snapshot is saved.
- **If it fails**: no backup, no change. Fix the connection (Step 2), run again; no CLI: `references/manual-adb.md`.

## Step 5 of 7 — Choose

- **Say** first: "If you're not sure what to remove, we can remove only the ads and spam (you untick
  anything you use), or common apps marked low risk (you see what each one stops and tick each one)."
  Ads: one checklist from `ads --json` (`references/ads.md`); Android 12 or older: mark `silence`
  rows "you do this on the phone". Common apps: `references/common.md`. If they want more: "What
  bothers you most: ads, battery, slowness, storage, or all of it?" Then ask only what matters for
  the apps in this phone's plan, one per message, at most about 10; group similar apps ("Do you use a
  smartwatch with this phone?"). An updater the CLI does not protect: "Keep its automatic updates, or
  update by hand?" Never ask about protected ones or ask the person to judge a package name. Plan as
  a short table (app, why, what would stop working, action). End: "Shall I go ahead with these?"
- **Run**: only ads and spam: `cleanyourphone ads --json`; common apps (any phone, no profile needed):
  `cleanyourphone common --json`, showing each risk word (low, care, expert) and what stops working
  (`--lang es` for both when you speak Spanish). More: `cleanyourphone plan --profile <profile-id>` (id
  from `doctor` or `cleanyourphone profiles`), `cleanyourphone roles`, `cleanyourphone protected`. No profile,
  or only a `documented` one: offer `common` first; for more, `cleanyourphone list --state enabled` and `references/triage.md`.
- **Done when**: the person approved the checklist or table; from `ads`, only what stays ticked. Only
  `disable` rows of a `device` profile tested on this build (`doctor`: `Auto-apply`) skip the per-row
  question; every other row needs an explicit yes; `never` rows are never offered.
- **If it fails**: a package you cannot identify, or the person is unsure about a row: keep it; unknown means keep (`references/triage.md`).

## Step 6 of 7 — Apply

- **Say**: "I'll turn off the approved apps in small groups and check the phone after each group.
  They are turned off, not deleted. About a minute per group."
- **Run**: at most 5 packages per batch, then verify: `cleanyourphone disable <package> [<package> ...]`
  followed by `cleanyourphone verify` (it also checks the dialer, SMS, Home and keyboard holders).
  `ads` rows are pre-filtered and `disable`/`silence` re-check Rules 3–4: no extra check needed.
  - `silence` rows: on Android 13 or newer (`silence_supported` is true) use
    `cleanyourphone silence <package> [<package> ...]`, same batches and `verify`. On Android 12 or older
    each is an "open this screen on your phone" step: say what to switch off, run `cleanyourphone ads
    open <package> --notifications`, wait for "done"; nothing is recorded or verified.
  - `common` rows: test restart after the first batch: `cleanyourphone reboot --wait`, then the person
    checks calls, SMS, the camera and the home screen; all work, go on (`references/common.md`).
  - More than 10 packages approved: after the first 10, `cleanyourphone reboot --wait` (it waits before restarting; say it as in Step 7).
- **Done when**: every batch passed `verify`, every approved package shows as disabled (or silenced)
  and any already done is noted. Keep updaters unless they chose updating by hand.
- **If it fails**:
  - A disable or silence prints `SecurityException` or `Error`, or the change did not happen: stop
    and relay the hint at the end of the `error:` text (Xiaomi: **USB debugging (Security settings)**;
    `references/triage.md`, Brand notes). No hint: the firmware refuses; nothing to debloat there.
  - `verify` fails, or the dialer, SMS, Home, keyboard, notifications, mobile data, Wi-Fi, Bluetooth
    or Play Services stops working: `cleanyourphone enable <the batch>` (silenced: `unsilence`) at
    once, then stop and open `references/recovery.md`.

## Step 7 of 7 — Finish

Order: restart → `verify` → the person's checks → report → close ADB last (recovery needs ADB).

- **Say**: "I'll restart the phone once and check it. When it has restarted, unlock it (with the screen
  locked I cannot reach it)." Over Wi-Fi add: "After the restart we'll scan the code again" (a data
  cable avoids that: offer it). Then: "Which apps do you use every day?" After the restart give the
  checks a few at a time: always call and receive a call, send and receive an SMS, type in a text box,
  press Home and open the app list, pull down notifications, check an alarm, Wi-Fi and mobile data off
  and on; then only what they use: camera, banking, WhatsApp, Bluetooth, hotspot, NFC payment, Wi-Fi calling, smartwatch, eSIM.
- **Run**: `cleanyourphone reboot --wait` (waits 15 s so the phone saves the changes, restarts once,
  waits up to 180 s, runs `verify`; give the shell at least 300000 ms). Exit 1: see `references/recovery.md`.
  Exit 2: do its `Next:` line (`unauthorized`/`offline` → unlock and accept; `wifi_dropped` →
  Wireless debugging on, `cleanyourphone connect --qr`, `verify`). Then `cleanyourphone bench
  snapshot --label after`, `cleanyourphone bench compare <before> <after>` (paths: `bench list`),
  `cleanyourphone report`. Fewer ads: Private DNS (`references/dns.md`).
  - Give them the report: model, Android and build; backup path; what was turned off, silenced or
    kept, and why (one line each); apart, switches they turned off by hand ("undo by hand: turn
    notifications back on in that app's settings"); DNS state; before/after numbers ("measured on
    this phone, approximate, not causal"); undo `cleanyourphone restore` (record lost: `restore --from-backup <backup-folder>`).
  - Say how to undo later: "To get back what I changed, ask your assistant to run `cleanyourphone
    restore`. First turn USB debugging (or Wireless debugging) on again, like today. Switches you
    turned off yourself go back on in the same screens." Also: if something stops working later →
    `cleanyourphone bisect start` (`references/recovery.md`); after a system update →
    `cleanyourphone recheck`, then `reapply` after a new `backup`; to keep your choices →
    `cleanyourphone export --out <file>` (`import <file>` plans them on a phone later).
  - Only after their checks pass, close ADB with them: turn off **Wireless debugging**, then run
    `adb kill-server`; turn off **USB debugging** unless they want to keep it; tap **Revoke USB
    debugging authorisations** (Spanish: "Revocar autorizaciones de depuración USB"; names vary);
    unplug the cable, and check that `adb devices` no longer lists the phone.
- **Done when**: `verify` passes after the restart, their checks work, they have the report and the
  undo instructions, and `adb devices` no longer lists the phone.
- **If it fails**: anything they test fails → keep ADB open, do not disable more, follow
  `references/recovery.md`. A package the firmware re-enabled at boot: record it, do not fight it.

## Stop conditions

Stop immediately, explain what happened in plain words, and do not improvise if (in `doctor`,
`unknown` counts as yes: unknown is not permission):

- It is not an Android phone, or it is an Android TV or box (`ro.build.characteristics` contains
  `tv` or `box`): send them to https://cleanyour.tv.
- It is managed: `doctor` shows `Managed ..... yes` (a Device Owner or Profile Owner) or `unknown`.
- `doctor` shows more than one user (`pm list users`: work profile, guest, clone), or `unknown`.
  Xiaomi Second Space and Dual apps count. Say: "While a second space or cloned apps are on, I can't
  safely change apps. You can remove them yourself in Settings (it can delete what is inside)."
  Spanish: «Mientras haya un segundo espacio o apps duplicadas, no puedo cambiar apps con seguridad.
  Puedes quitarlos tú en Ajustes (puede borrar lo que tengan dentro).» Never remove users with adb.
- Android 5 (SDK below 23): read-only; only `doctor`, `probe`, `list` and `report` work (`plan`, `common`
  refuse). Android 6–7 (SDK 23–25): say it is not yet tested on a real phone; go on only on a yes. Android 6
  with no Home app chosen with "Always": every change refuses; the fix is in `references/triage.md`.
- Battery below 30%: ask them to charge first (a reboot is coming), then continue.
- ADB stays unauthorized or offline, or the phone is not connected.
- `pm disable-user` is refused for every package.
- The phone boot-loops, or Home, dialer, SMS, keyboard, notifications, data or Wi-Fi breaks (`references/recovery.md`).
- The person says stop, or asks for root, a ROM, unlocking or uninstalling.

## Where to look next

| File | Open it when |
|---|---|
| `references/connect.md` | Connecting fails, a brand's menus differ, or you need the pairing-code or manual path. |
| `references/ads.md` | Step 5 "only ads and spam": relay `ads` output, guides, `ads open`, silence. |
| `references/common.md` | Step 5 "common apps, low risk": risk words, batches, the test restart, Android 6–7. |
| `references/triage.md` | Building the plan: good candidates, what to ask, profiles, unknown packages. |
| `references/recovery.md` | Anything breaks: restore, manual undo, safe mode, boot loop. |
| `references/dns.md` | The person wants ad-blocking Private DNS (after Step 6 is stable). |
| `references/manual-adb.md` | The CLI cannot be used: raw `adb` for backup, benchmark, disable and reboot. |
| `references/feedback.md` | The person asks to send feedback or request a profile for their phone. |

Human docs: `docs/CONNECT.md`, `docs/SAFETY.md`, `docs/RESTORE.md`, `docs/ADS.md`, `docs/BATTERY.md`, `docs/FAQ.md`.
