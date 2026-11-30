# Common apps, low risk

Open this file from Step 5 of `SKILL.md` when the person wants the "common apps" choice: it works
on any supported phone, with or without a profile. Nothing here changes the guards: `disable`,
`verify` and `reboot --wait` stay the only way to change or check the phone.

## Get the list

```bash
cleanyourphone common --json            # low-risk rows only; add --lang es when you speak Spanish
cleanyourphone common --json --all      # also care and expert rows (ask about each)
```

JSON: `{"brand", "sdk", "tested_android", "rows": [{"package", "name", "what", "breaks", "risk",
"alternative"}]}`. Texts are `{en, es}` (use `--lang es` or read the `es` text). The list already
leaves out protected packages, the dialer, SMS and Home apps, the keyboard, the profile's `never`
list, anything `bisect` found to be needed and anything already changed. Rows are sorted by risk,
then name. An empty list is a fine answer: say "nothing common to remove on this phone" and stop.

The list may include apps the person installed themselves (many brands preload apps as ordinary
removable apps, so the CLI cannot tell them apart). Each row is still the person's choice.

Exit 2: the phone is Android 5 (read-only: `Android 5: CleanYourPhone can only show a report on this
phone; it cannot turn apps off without root.`), or its roles cannot be read. Say that in plain words
and change nothing. On Android 6, "cannot read the current HOME app" means no Home app was chosen
with "Always": the fix is in `references/triage.md` (Android 5 to 7).

## Show it

- One checklist. Each row: the name, what it is (`what`), what stops working (`breaks`), the risk
  word and, if there is one, the `alternative`.
- Risk words are exactly `low`, `care`, `expert`. Say them in the person's language ("low: safe for
  most people", "care: check you do not use it", "expert: only if you know why"), never as a
  recommendation.
- Nothing is pre-ticked. The person ticks what they want gone. Unsure about a row: leave it off
  (unknown means keep).
- `care` and `expert` rows only come from `--all`; ask about each one on its own.

## Apply

1. `cleanyourphone backup` first (Step 4 already did it).
2. `cleanyourphone disable <up to five packages>`, then `cleanyourphone verify`. Five at most per
   batch; any failure: `cleanyourphone enable` the whole batch and stop.
3. **Test restart after the first batch.** Run `cleanyourphone reboot --wait` (give the shell at
   least 420000 ms: up to 180 s to boot, then up to 180 s for the person to unlock, set with `--unlock-timeout`). Then have the person check, one message at a time: a call in and out, an SMS,
   the camera, and the home screen. If it reports `status: "different_phone"`, another phone came
   back: connect the phone you were cleaning and run `cleanyourphone verify`. When it says "Unlock the
   phone with your PIN, pattern or password", pass that on: it waits for the first unlock before it
   checks. Any other failure (exit 2: `offline`, `unauthorized`, `wifi_dropped`, `timeout`,
   `disconnected` (the phone dropped off USB: cable, unlock, accept "Allow USB debugging"), `locked` (not unlocked within `--unlock-timeout`); exit 1: `verify_failed`) ends the
   round: do its `Next:` line, apply no more batches, then `cleanyourphone verify` or
   `cleanyourphone restore`.
4. If all four work, apply the remaining batches (each followed by `verify`), then one final
   restart as in Step 7.
5. If something fails: `cleanyourphone restore` puts everything back; to find which app did it, use
   `cleanyourphone bisect start` (`references/recovery.md`).

## Android 6–7

On SDK 23–25 `common --json` has `"tested_android": false`. Say it once, before the checklist:
"Android 6–7: not yet tested on a real phone" (Spanish: "Android 6–7: aún no probado en un móvil
real"), then go on only if the person says yes. Use a USB cable (Wi-Fi pairing needs Android 11).
Android 5 never gets this path: it is read-only.
