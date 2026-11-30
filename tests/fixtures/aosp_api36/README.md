# AOSP transcripts for Android 16 (SDK 36)

`tests/test_role_versions.py` replays these files. They are **not captured from a phone**; they are
written in the output shape of the AOSP source at `refs/heads/main`. Package names are examples.

- `packages/modules/Permission` `service/java/com/android/role/RoleShellCommand.java`:
  `runGetRoleHolders` does `getOutPrintWriter().println(String.join(ROLE_HOLDER_SEPARATOR,
  roleHolders))` with `ROLE_HOLDER_SEPARATOR = ";"`: one line, or an empty line when the role has
  no holder (`cmd_role_ASSISTANT.out`). → `cmd_role_<ROLE>.out`
- `frameworks/base` `services/core/java/com/android/server/pm/PackageManagerShellCommand.java`:
  `query-activities --brief` prints `<n> activities found:`, `  Activity #i:`, a `priority=…`
  line and `flattenToShortString()`. → `query-activities_home.out`
- `settings get secure default_input_method` prints the IME component.
