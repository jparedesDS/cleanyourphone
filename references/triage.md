# Triage: which packages to disable, ask about, or keep

Open this file from Step 5 of `SKILL.md`, when you build the plan. The CLI refuses protected
packages on its own; the full never-disable list comes from `cleanyourphone protected` (source of
truth: `tools/protected.py`). Do not copy that list anywhere.

## Profiles and their verification level

`cleanyourphone plan --profile <profile-id>` shows a profile's plan for the connected phone.
`cleanyourphone profiles` lists profile ids. Check the profile's `verification` first:

- `device`: tested on that model and build. It may have a `disable` list, and may be auto-applied
  only when the current build is in `tested`.
- `documented`: built from a firmware dump, not tested on a phone. It has **no** `disable` list and
  must never be auto-applied. Every row is `ask` or `keep`; explain the source and ask per package.
- `reference`: generic guidance only. No `disable` list; cannot be auto-applied.

A profile separates:

- `disable`: tested on that model/firmware, low risk. Only `device` profiles have it.
- `ask`: user-facing or dependency-heavy; ask first.
- `never`: protected for that model.

Only the `disable` rows of a `device` profile can be applied after the person approves the plan.
`ask` rows need an explicit yes per row (or a checklist the person ticks). `never` rows are not
negotiable. A `documented` profile is for asking, never for batch-applying.

## Unknown packages: classify by hand

If there is no exact profile, or the only match is `documented`, find out what every package is
before you touch it:

```bash
cleanyourphone list --state enabled
cleanyourphone roles
adb shell dumpsys package <package> | grep -E "versionName|installerPackageName|firstInstallTime|lastUpdateTime|enabled="
adb shell cmd package resolve-activity --brief <package>
```

(On Windows PowerShell use `findstr` or `Select-String` instead of `grep`.)

If the name is still unclear, search the web for the exact package name plus the model, or ask the
person. **Do not guess from the name alone.** A package called `*.service` or `*.provider` is not
automatically safe, and a package called `*.analytics` is not automatically the one you think.

## The plan table

Show a short table and wait for approval:

| Package | App | Why | What breaks | Action |
|---|---|---|---|---|
| `com.samsung.android.app.spage` | Samsung Free | Ad/recommendation surface | Samsung Free disappears | disable |
| `com.google.android.apps.wellbeing` | Digital Wellbeing | Screen-time telemetry | Screen-time reports | ask |
| `com.google.android.gms` | Play Services | Push, banking, backups | Almost everything | never |

For a non-technical person, lead with the "App" and "What breaks" columns in plain words; the
package name can stay in a smaller column or at the end.

## Good candidates (after checking the exact package on that model)

- OEM ad and recommendation surfaces: Samsung Free (`com.samsung.android.app.spage`), Xiaomi MSA
  (`com.miui.msa.global`), Xiaomi GetApps (`com.xiaomi.mipicks`), `com.miui.systemAdSolution`,
  Motorola demo/help apps, carrier "app store" and "games" preloads.
- Telemetry and feedback: `com.google.android.feedback`, OEM analytics packages whose only
  components are services and receivers. Anything under `com.google.android.gms.*` is protected:
  Play Services is one package family, and disabling a subpackage can break push, location, banking
  or Play Integrity.
- Duplicate content apps the person already replaces: OEM browser, email, calendar, gallery, music,
  video, file manager, notes. Ask which one they actually use.
- Unused preloads: Facebook/Microsoft/LinkedIn installers on Samsung, "Partner Bookmarks", games,
  movie stores, "Tips", "Community", "Members".

## Ask, do not assume

Ask only about the ones that are in this phone's plan, one question per message.

- The OEM dialer, SMS, contacts, camera, gallery, clock, calculator, file manager, keyboard,
  launcher. The stock launcher often provides the Recents screen even when another launcher is set
  (Pixel Launcher Quick Switch, Samsung One UI Home). Do not disable it just because the person uses
  Nova or another launcher; keep it unless they accept losing Recents.
- Google app suite: Gmail, Photos, Maps, YouTube, Drive, Meet, Calendar, Keep, Messages, Phone.
- Bixby, Samsung Cloud, Link to Windows, DeX, Secure Folder: ask. Samsung Pass, Samsung Wallet/Pay
  and Knox are **never** (protected): they hold passwords, payments and the security platform.
- Xiaomi Cloud, Mi Mover, Mi Video, Mi Music, Game Center, Themes: ask. The Security app
  (`com.miui.securitycenter`), Permission Center and PowerKeeper are **never** (protected).
- VoLTE/RCS/IMS, SIM Toolkit, carrier config, Wi-Fi calling, hotspot, eSIM.
- VPN, private DNS apps, password managers, authenticators, banking, payments, work apps.
- Accessibility services, parental controls, smartwatch companions, Find My Device.
- Emergency alerts, cell broadcast, Android Auto, Wear OS, Nearby Share/Quick Share.
- OTA/firmware updaters: the main system updaters (Xiaomi, Samsung, Motorola, Oppo/OnePlus/Realme)
  are protected and never offered, so never ask about them: a phone that cannot update is less safe
  than one with a few extra apps. Ask "keep automatic updates, or update by hand?" only for an
  updater that is not protected, and keep it unless the person explicitly accepts updating by hand.

## Never

Everything `cleanyourphone protected` prints, plus the app that currently holds the dialer, SMS,
Home or keyboard role (`cleanyourphone roles`). The families it covers: the Android system, phone
and telephony, providers, permission controller, package installer, Play Services and Play Store,
WebView, extension services, emergency alerts, IMS and carrier config, eSIM/NFC, Bluetooth, Wi-Fi
and network stack, certificates and VPN dialogs, the file picker, and the OEM equivalents (Samsung
Knox/Pay/Pass, Xiaomi Security/PowerKeeper/Permission Center, Huawei system manager, ColorOS/OPPO
security and battery). It also protects packages that left phones in a boot loop with other debloat
tools, and resource or overlay APKs (names ending in `.resources`). A newer CLI can protect a package
you disabled earlier: `cleanyourphone recheck` lists it under `protected_now`; turn it back on with
`cleanyourphone enable <package>`. If a package matches, refuse. No override.

## Android 5 to 7

- Android 5 (SDK 21–22): read-only. Only `doctor`, `probe`, `list` and `report` work; `plan`,
  `common` and every change exit 2. Say "Android 5: CleanYourPhone can only show a report on this
  phone; it cannot turn apps off without root." and change nothing.
- Android 6–7 (SDK 23–25): it can change apps, but this was not yet tested on a real phone. Say so
  once ("Android 6–7: not yet tested on a real phone"), use a USB cable, go on only on a yes, and
  stay with low-risk rows (`references/common.md`). Roles are read with older commands; if one
  cannot be read the CLI refuses, as everywhere else.
- Android 6 (SDK 23) reads the Home app only from a Home app chosen with "Always". With none (most
  phones with one launcher), `plan`, `common`, `disable` and every change exit 2 with "cannot read the
  current HOME app". It is expected, not a fault. Fix: the person presses Home; if the phone asks
  which app to use, they pick their launcher and tap "Always" (or Settings → Apps → ⚙ → Home app).
  Then run the command again. No choice is offered: say nothing can be changed on this phone and stop.
- Android 10–13 without `cmd role get-role-holders`: roles are read with the older commands, as on
  Android 9. Android 10 and newer with an unreadable role service: the CLI refuses; do not work
  around it.
- realme and Honor have no documented profile: use the generic profile and `cleanyourphone common`.

## Brand notes

- Huawei/Honor without Google services: many `com.google.*` packages do not exist; do not apply a
  list written for another brand.
- Samsung: never suggest unlocking the bootloader; Knox is permanent.
- A userdebug/custom build (`ro.debuggable=1`) may use different package names from the retail ROM.
- Bootloader unlocked or custom ROM (`ro.boot.verifiedbootstate` not `green`, or
  `ro.boot.flash.locked` is `0`; `doctor` warns): warn and continue. Banking and DRM may already be
  affected; debloating does not change that.
- Xiaomi **Second Space** and **Dual apps** create extra Android users, so `doctor` shows more than
  one user and you must stop (SKILL.md, Stop conditions). Say: "Your phone has a second space or
  cloned apps. While that is on, I can't safely change apps." The person can look in Settings for
  Second Space or Dual apps; turning them off is their own decision (it can delete what is inside
  them) and is done in Settings, never by you. Never remove users with adb.
- Xiaomi: a `SecurityException` on disable usually means **USB debugging (Security settings)** in
  Developer options is off. It is a phone setting the person turns on (it may ask for a Mi account
  and a SIM); then try the batch once more. It is not a workaround: if it still fails, stop.
