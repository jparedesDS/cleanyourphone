# Manual ADB: when the CLI cannot be used

Use this only when `cleanyourphone` (or `python tools/phone.py`) cannot be installed or run. The CLI
runs the guardrails for you (protected list, role checks, journal, verify); by hand you must do each
one yourself. Same rules as `SKILL.md`: disable, never uninstall; back up first; one package per
shell call; at most 5 per batch, then check.

On Windows PowerShell, replace `grep` with `findstr`.

## Back up (Step 4)

Save every output to a timestamped folder and tell the person where it is:

```bash
adb shell pm list packages -f
adb shell pm list packages -d
adb shell pm list packages -e
adb shell pm list packages -s
adb shell pm list packages -3
adb shell getprop
adb shell settings list global
adb shell settings list secure
adb shell settings list system
adb shell cmd role get-role-holders android.app.role.DIALER
adb shell cmd role get-role-holders android.app.role.SMS
adb shell cmd role get-role-holders android.app.role.HOME
adb shell cmd role get-role-holders android.app.role.EMERGENCY
adb shell settings get secure default_input_method
adb shell ime list -s
adb shell cmd package query-activities -a android.intent.action.MAIN -c android.intent.category.HOME
adb shell pm list users
adb shell dumpsys device_policy
adb shell dumpsys battery
```

## Benchmark before and after

Save these before the first change and again after the reboot, under the same conditions:

```bash
adb shell cat /proc/meminfo
adb shell ps -A -o NAME
adb shell pm list packages -e
adb shell pm list packages -d
adb shell pm list packages -s
adb shell pm list packages -3
adb shell settings get global window_animation_scale
adb shell settings get global transition_animation_scale
adb shell settings get global animator_duration_scale
adb shell settings get system peak_refresh_rate
adb shell settings get global low_power
adb shell settings get global private_dns_mode
adb shell settings get global private_dns_specifier
```

Keep the output with the backup. Compare free RAM, processes, enabled and disabled package counts,
animation scales, refresh rate and DNS. Say "measured on this phone, approximate, not causal".

## Check the phone (Step 3)

```bash
adb devices -l
adb shell getprop ro.build.characteristics
adb shell getprop ro.build.version.sdk
adb shell getprop ro.boot.verifiedbootstate
adb shell getprop ro.boot.flash.locked
adb shell getprop ro.debuggable
adb shell dumpsys device_policy
adb shell pm list users
adb shell dumpsys battery
```

## Disable (Step 6)

Exactly one package per call, and confirm it:

```bash
adb shell pm disable-user --user 0 <package>
adb shell pm list packages -d | grep <package>
```

Before each one, check it is not in the protected list (`tools/protected.py`; read it from the
repository if the CLI is missing) and does not hold the dialer, SMS, Home or keyboard role (the
`cmd role` and `default_input_method` commands above). Check the roles again after every batch.

`cleanyourphone restore` cannot see changes made with raw `adb`. Keep your own list of every package
you disabled in this session and enable from that list. The backup's `disabled.txt` is the phone's
**pre-session** disabled list, not a change log.

## Verify after each batch

```bash
adb shell cmd role get-role-holders android.app.role.DIALER
adb shell cmd role get-role-holders android.app.role.SMS
adb shell cmd role get-role-holders android.app.role.HOME
adb shell settings get secure default_input_method
adb shell pm list packages -e | grep -E "com.google.android.gms|com.android.vending"
```

Each role must still have a holder and Play Services must still be enabled. If not, re-enable the
batch (`adb shell pm enable <package>`, one per call) and stop.

## Reboot and check (Step 7)

```bash
adb shell sync
adb reboot
adb wait-for-device
adb shell getprop sys.boot_completed
adb shell pm list packages -d
```

Wait 15 seconds after the last change before rebooting, and until `sys.boot_completed` is `1`.
Compare the disabled list with your session list: some OEM firmware re-enables packages at boot.
Record those instead of fighting them.
