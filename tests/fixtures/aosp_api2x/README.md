# AOSP transcripts for Android 6–9 (SDK 23–28)

`tests/test_old_android.py` replays the files in `aosp_api23/`, `aosp_api24/`, `aosp_api25/`,
`aosp_api26/` and `aosp_api28/` (SDK 29 replays `aosp_api28/` to prove the refusal there).
They are **not captured from a phone**. Each one is written by hand in the exact output shape of the
AOSP source listed below, at the tag given. Package names are examples. Android 6–7 is labelled
"Android 6–7: not yet tested on a real phone" until a maintainer tests a real device.

Sources are `https://android.googlesource.com/platform/<project>/+/refs/tags/<tag>/<path>`.
Tags used: `android-6.0.1_r81` (SDK 23), `android-7.0.0_r1` (SDK 24), `android-7.1.2_r1` (SDK 25),
`android-8.0.0_r1` (SDK 26), `android-8.1.0_r1` (SDK 27), `android-9.0.0_r1` (SDK 28),
`android-10.0.0_r1` (SDK 29).

**The legacy reads are used only when `0 < SDK < 29`.** The role service exists from Android 10
(`services/core/java/com/android/server/role/RoleManagerService.java`: HTTP 404 at
`android-8.1.0_r1` and `android-9.0.0_r1`, present at `android-10.0.0_r1`). On SDK ≥ 29, or when
the SDK cannot be read, `Can't find service: role` is a failed read and every write, `ads` and
`common` refuse (`test_sdk_29_role_service_unavailable_refuses`). The one exception is
`Unknown command: get-role-holders` on SDK 29–33, a role service without that subcommand:
see `tests/fixtures/oneplus_api30/README.md`.

## Which read each SDK uses

| Read | SDK 23 | SDK 24–28 | Unreadable means |
|---|---|---|---|
| `cmd role` | no `cmd` binary | `Can't find service: role` (26–28: `cmd: Can't find service: role`) | legacy reads below |
| DIALER | `telecom get-default-dialer` | same | refuse on a phone with telephony |
| SMS | `settings get secure sms_default_application` | same, then `cmd package resolve-activity` + `query-activities` | refuse on a phone with telephony |
| HOME | `dumpsys package preferred` (the "Always" choice) | `cmd package resolve-activity` + `query-activities` | refuse |
| Keyboard | `settings get secure default_input_method` | same | refuse |

On SDK 23 a phone whose owner never chose a Home app with "Always" (usually a phone with one
launcher) has no readable HOME. Every write, `ads` and `common` refuse there. This is deliberate
(plan Review Focus 3): the tool never assumes the stock launcher, and the app on screen is never
taken as Home.

## Citations

### `cmd` and `cmd role`

- `frameworks/native` `cmds/cmd/cmd.cpp`: absent at `android-6.0.1_r81` (HTTP 404). The shell then
  answers `/system/bin/sh: cmd: not found` (mksh; not an AOSP framework string, matched loosely by
  `adb._cmd_role_missing`, any other text raises and refuses). → `aosp_api23/cmd.out`
- Same file at `android-7.0.0_r1` and `android-7.1.2_r1`: `aerr << "Can't find service: " << argv[1]`
  then `return 20`. There is no `role` service before Android 10. → `aosp_api24|25/cmd_role.err`
- Same file at `android-8.0.0_r1`, `android-8.1.0_r1` and `android-9.0.0_r1`:
  `aerr << "cmd: Can't find service: " << argv[1]` then `return 20`. → `aosp_api26|28/cmd_role.err`
- `system/core` `adb/transport.cpp`: no `shell_v2` feature at `android-6.0.1_r81` (present at
  `android-7.0.0_r1`, `kFeatureShell2`). So on SDK 23 `adb shell` merges stderr into stdout and
  exits 0; the fake phone does the same.

### DIALER: `telecom get-default-dialer`

- `frameworks/base` `cmds/telecom/src/com/android/commands/telecom/Telecom.java` at all three tags:
  `COMMAND_GET_DEFAULT_DIALER = "get-default-dialer"`;
  `runGetDefaultDialer()` does `System.out.println(mTelecomService.getDefaultDialerPackage())`.
  `cmds/telecom/Android.mk` installs the `telecom` script. Absent at `android-5.1.1_r38` (404).
  Unchanged `runGetDefaultDialer` at `android-8.0.0_r1`, `android-8.1.0_r1` and `android-9.0.0_r1`;
  `DefaultDialerManager.getDefaultDialerApplication` at `android-9.0.0_r1` has the same
  setting → system dialer → `null` order.
  → `telecom_get-default-dialer.out`, `telecom_get-default-dialer_null.out`
- `packages/services/Telecomm` `src/com/android/server/telecom/TelecomServiceImpl.java`
  (`android-6.0.1_r81`, `android-7.0.0_r1`): `getDefaultDialerPackage()` clears the calling
  identity (no permission needed) and returns `DefaultDialerManager.getDefaultDialerApplication`.
- `frameworks/base` `telecomm/java/android/telecom/DefaultDialerManager.java`
  (`android-6.0.1_r81`, identical at `android-7.1.2_r1`): the `dialer_default_application`
  setting if it is an installed dialer, else the system dialer, else `null`. So `null` is a
  definitive "no dialer": the tool does not fall back to a possibly stale setting then.

### SMS and keyboard: `settings get secure …`

- `frameworks/base` `core/java/android/provider/Settings.java` at `android-6.0.1_r81`:
  `SMS_DEFAULT_APPLICATION = "sms_default_application"`,
  `DIALER_DEFAULT_APPLICATION = "dialer_default_application"`,
  `DEFAULT_INPUT_METHOD = "default_input_method"` (all in `Secure`).
- `frameworks/base` `cmds/settings/src/com/android/commands/settings/SettingsCmd.java` at
  `android-6.0.1_r81`: `get` prints `getForUser(...)` with `println`, i.e. the value or `null`.
  → `settings_secure_*.out`, `settings_secure_null.out`

### HOME on SDK 23: `dumpsys package preferred`

- `frameworks/base` `services/core/java/com/android/server/pm/PackageManagerService.java` at
  `android-6.0.1_r81`: dump argument `"pref"`/`"preferred"` → `DUMP_PREFERRED`, which prints
  `Preferred Activities User <n>:` through `PreferredIntentResolver.dump(pw, title, "  ", pkg,
  true, false)`. `findPreferredActivity` skips entries with `always && !pa.mPref.mAlways` and
  drops entries whose set changed (`sameSet`), so a MAIN+HOME entry with `mAlways=true` is what
  Home resolves to.
- `services/core/java/com/android/server/IntentResolver.java` (`dump`, `dumpMap`): section
  titles (`Non-Data Actions:` …), the key line (`      android.intent.action.MAIN:`), then each
  filter at 8 spaces.
- `services/core/java/com/android/server/pm/PreferredComponent.java` (`dump`):
  `<identityHashCode hex> <pkg/.Class>`, then ` mMatch=0x… mAlways=<bool>`, then `  Selected from:`
  and the set, each `flattenToShortString()`.
- `core/java/android/content/IntentFilter.java` (`dump`): `Action: "…"`, `Category: "…"`,
  `Scheme: "…"`.
  → `dumpsys_package_preferred*.out` (HOME chosen; none chosen; another user only; not "Always")

### HOME, SMS and DIALER on SDK 24–28: `cmd package`

- `frameworks/base` `services/core/java/com/android/server/pm/PackageManagerShellCommand.java`:
  absent at `android-6.0.1_r81` (404). At `android-7.0.0_r1` and `android-7.1.2_r1`:
  `resolve-activity` → `runResolveActivity` (`No activity found`, else `printResolveInfo`);
  `query-activities` → `runQueryIntentActivities` (`<n> activities found:`, `  Activity #i:`, then
  `printResolveInfo` with prefix `    `). With `--brief`, `printResolveInfo` prints
  `priority=… preferredOrder=… match=0x… specificIndex=… isDefault=…` and then
  `ComponentName.flattenToShortString()`.
  → `resolve-activity_home.out`, `query-activities_home.out`
- Same file at `android-8.0.0_r1`, `android-8.1.0_r1` and `android-9.0.0_r1`: the same
  `resolve-activity` / `query-activities` cases, `--brief` option, `No activity found` /
  `<n> activities found:` / `  Activity #i:` lines and `printResolveInfo` (`priority=…` then
  `flattenToShortString()`). `runResolveActivity` now passes `intent.getType()`; no output change.
  → `aosp_api26|28/resolve-activity_home.out`, `query-activities_home.out`
- With no default, `resolveIntent` returns the chooser: `PackageManagerService` uses
  `com.android.internal.app.ResolverActivity` (or `config_customResolverActivity`). That activity
  is not in the `query-activities` list, so the tool treats HOME as unknown.
  → `aosp_api25/resolve-activity_home_chooser.out`

### Writes and the backup listing (checked, no per-SDK fallback needed)

- `frameworks/base` `cmds/pm/src/com/android/commands/pm/Pm.java` at `android-6.0.1_r81`:
  `disable-user` and `enable` → `runSetEnabledSetting`, which accepts `--user USER_ID` and prints
  `Package <pkg> new state: disabled-user|enabled`. `list packages` takes `-d -e -s -3 --user` and
  prints `package:<name>`. `list users` prints `Users:` and `\tUserInfo{…} running`.
- Same file at `android-7.0.0_r1` and `android-7.1.2_r1`: `disable-user`/`enable` stay in
  `Pm.java` (same output); `list` goes to `cmd package list` (`PackageManagerShellCommand.runListPackages`,
  same `package:` lines and options) and `list users` to `cmd user list`
  (`UserManagerService.runList`, same `Users:` format).
  → `pm_disable-user.out`, `pm_enable.out`
- `android-8.1.0_r1`: `Pm.java` still handles `disable-user` (and `enable`) with `--user` and
  `Package <pkg> new state: …`; `list` goes to `cmd package`. `android-9.0.0_r1`: `cmds/pm/pm` is
  `cmd package "$@"`; `PackageManagerShellCommand` has `enable` / `disable-user` (`--user`,
  `Package <pkg> new state: …` via `getOutPrintWriter()`) and `runListPackages` (`-d -e -s -3
  --user`, `package:` lines).

### Device policy

- `frameworks/base` `services/devicepolicy/.../DevicePolicyManagerService.java` and `DeviceOwner.java`
  at `android-6.0.1_r81`, `Owners.java` at `android-7.1.2_r1`, `android-8.1.0_r1` and
  `android-9.0.0_r1`: `Device Owner: ` and
  `Profile Owner (User <n>): ` headings, then `admin=…`. The `Profile Owner (User <n>):` form was not
  recognised before this change; it now counts as managed.
  → `dumpsys_device_policy.out`, `aosp_api23/dumpsys_device_policy_profile_owner.out`
