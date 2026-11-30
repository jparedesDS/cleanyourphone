# OnePlus 6T, Android 11 (SDK 30): roles without `get-role-holders`

`tests/test_role_versions.py` replays these files (SDK 29 replays them too). They are the output of
read-only commands on a OnePlus 6T (`OnePlus/OnePlus6T/OnePlus6T:11/RKQ1.201217.002/2111252327`),
trimmed to system packages: a third-party SMS app in `query-activities_sms.out` was removed.

| File | Command |
|---|---|
| `cmd_role_get-role-holders.out` | `cmd role get-role-holders android.app.role.DIALER` (stdout, exit 255) |
| `telecom_get-default-dialer.out` | `telecom get-default-dialer` |
| `settings_secure_null.out` | `settings get secure dialer_default_application` and `sms_default_application` |
| `settings_secure_default_input_method.out` | `settings get secure default_input_method` |
| `resolve-activity_home.out`, `query-activities_home.out` | `cmd package resolve-activity|query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME` |
| `resolve-activity_sms.out`, `query-activities_sms.out` | the same for `-a android.intent.action.SENDTO -c android.intent.category.DEFAULT -d sms:` |
| `resolve-activity_dial.out` | the same for `-a android.intent.action.DIAL` |
| `dumpsys_role.out` | `dumpsys role` (the hash zeroed, a third-party browser holder removed) |

Why: Android 10–13 have the role service but its shell command has no `get-role-holders`:
`frameworks/base` `services/core/java/com/android/server/role/RoleManagerShellCommand.java` at
`android-11.0.0_r1` knows only `add-role-holder`, `remove-role-holder` and `clear-role-holders`;
`packages/modules/Permission` `service/java/com/android/role/RoleShellCommand.java` has no
`get-role-holders` case at `android-12.0.0_r1`, `android-12.1.0_r1`, `android-13.0.0_r1` and
`android-13.0.0_r83`, and has one at `android-14.0.0_r1`. Any other subcommand goes to
`handleDefaultCommands`, which prints `Unknown command: <cmd>` (exit 255, as on this phone). On
`29 <= SDK < 34` the tool then reads `dumpsys role` (`RoleUserState.dump` through
`DualDumpOutputStream`: `user_states`, `user_id`, `roles`, `name`, `holders`), and the legacy reads
when that dump cannot be parsed; on SDK ≥ 34 or an unknown SDK it refuses. The
Permission module is updated through Google Play system updates, so a 12–13 phone may already
have `get-role-holders`; it then takes the normal path.
