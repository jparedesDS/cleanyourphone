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

## Something stopped working later: find which change did it

Use this when the phone works but one thing does not (an app, a feature, notifications from an app)
and you do not know which change caused it. If calls, SMS, Home, the keyboard, mobile data or Wi-Fi
broke, do not search: undo with the section above first.

`cleanyourphone bisect` turns half of the suspect changes back on, the person tests, and the answer
halves the list again. Every step goes through the same guards as `disable` and `silence` and runs
`verify`. The search is saved per phone, so it survives a closed session or an unplugged cable.

1. Say: "I'll turn some of the apps back on, and you tell me if the problem is still there. It takes
   a few short tests." Then run `cleanyourphone bisect start` (`--last-session` to look only at the
   last cleanup). It prints the test number, how many changes are still suspect and "up to N
   test(s) left": N is a worst case, say "up to N tests", never "exactly".
2. Ask the person to try the thing that broke, one question per message. In Spanish: "Prueba otra
   vez lo que fallaba. ¿Sigue fallando?" In English: "Try it again. Is it still broken?"
3. The answer decides the next command:
   - It works now: `cleanyourphone bisect fixed`.
   - It still fails: `cleanyourphone bisect still-broken`.
   Then relay the new test and ask again (step 2). With `--json` the state is in `state`, the apps
   of this test in `testing`, and the worst case in `steps_left`.
4. The search ends with one of these, already put in place by the CLI; say it in plain words:
   - `found`: the app named in `culprit` stays on, every other change is back, and `ads` will not
     offer it again.
   - `not_caused` with a non-empty `together`: undoing those apps together made it work, but no
     single one did; they may work together. Every change is back in place. Ask if they want to keep
     them all on (`cleanyourphone enable <package>` or `cleanyourphone unsilence <package>`, at most
     5 per batch). Do not say CleanYourPhone did not cause it.
   - `not_caused` with an empty `together`: it still failed with every change undone, so
     CleanYourPhone did not cause it; every change is back. Look for another cause (an update, a
     setting, the app itself).

**Unsure.** If the state is `unsure`, the search is not over and takes no answer: an app in it can no longer be
changed (it was removed, became protected or a role holder). `bisect status` names it (`dropped` in
`--json`). CleanYourPhone names no culprit from these tests; say so. Run `cleanyourphone bisect
restart`: it puts every change back and starts a new search without that app. Or stop with
`cleanyourphone bisect abort`. `fixed` and `still-broken` are refused in this state.

**Resume.** Lost track, a new session, or the cable came out: `cleanyourphone bisect status` shows
the current test and what to ask. `doctor` also prints a `Bisect` line while a search is open. If
`pending` is set (in `--json`) or the output says "the last step did not finish", run the command it
names again (for example `cleanyourphone bisect fixed`); do not answer a different one.

**Stop.** `cleanyourphone bisect abort` stops the search and puts every change back as it was
before the search. `cleanyourphone restore` is always available too, during a search or after it:
it undoes everything this tool changed and ends any search.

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
