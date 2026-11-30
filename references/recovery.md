# Recovery: if something breaks

Open this file the moment anything goes wrong in Steps 6 or 7 of `SKILL.md`. The long human guide
is `docs/RESTORE.md`.

**Stop. Do not disable more packages.** Do not "fix it" by disabling something else. Tell the person
calmly what happened and that every change is reversible.

## The phone is still connected

1. Re-enable the last batch at once: `cleanyourphone enable <package> [<package> ...]`.
2. Or undo everything the CLI recorded: `cleanyourphone restore` (`--dry-run` first shows the
   list). It re-enables exactly what is in `~/.cleanyourphone/applied.json`, the undo journal.
3. If `restore` says there is no record (the journal is lost, or an older version made the changes
   over another connection), use the backup:
   `cleanyourphone restore --from-backup <backup-folder>`. It compares the backup's disabled list
   with the phone and shows what it would enable. Review the list with the person; add `--yes` only
   when it is correct.
4. Run `cleanyourphone verify` again.

The backup is the baseline; `applied.json` is the exact undo journal. The backup's `disabled.txt` is the
phone's **pre-session** disabled list, not a change log: it may contain packages that were already
disabled before you started.

## Manual undo (no CLI, or raw `adb` was used)

```bash
adb shell pm enable <package>
```

One package per call. If you disabled packages with raw `adb`, `restore` cannot see them: enable
from your own session list of every package you disabled. Then check:

```bash
adb shell pm list packages -d
```

## The phone does not boot, or boot-loops

Do not panic and do not factory reset yet.

1. **Safe mode**: on most phones, hold **Volume Down** while the phone boots (the maker's logo
   appears). Safe mode starts only the system apps.
2. From safe mode (or as soon as `adb devices` shows the phone), re-enable the last batch from the
   computer, or run `cleanyourphone restore`.
3. If ADB never comes back, follow `docs/RESTORE.md`: safe mode first, then ADB, then recovery.
4. A factory reset is the last resort. Before it, explain plainly what will be lost (everything not
   backed up: photos, chats, app data).

## Do not continue

If the phone is managed (work/MDM), a TV or box, or has more than one user, stop before changing
anything. If `pm disable-user` is refused for every package, the firmware does not allow it; stop
and say so. Do not retry in a loop and do not invent a workaround.
