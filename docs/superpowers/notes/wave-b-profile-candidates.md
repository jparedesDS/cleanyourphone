# Wave B profile candidates

Task B7 of the wave B plan: documented (ask-only) profiles for cheap, popular OPPO, realme, vivo,
TECNO, Infinix, Honor and Motorola phones sold in Spain and Latin America. A model with no public
dump gets no profile. Every profile is `verification: documented`, `tested: []`, `disable: []` and
`auto_apply: false`.

## Method

- Dumps come from the GitLab Android-Dumps group or, when GitLab has none, from the Android Dumps
  archive at <https://dumps.tadiphone.dev> (no `README.md` there; `build.prop` is cited instead).
- `all_files.txt` and the `build.prop` files of each dump were downloaded; `scripts/dump_inventory.py`
  lists the package candidates.
- OEM dumps name APK folders after the app, not the package (`TranssionCalculator/`,
  `OppoWeather2/`). So each non-overlay APK listed in `all_files.txt` was streamed only until its
  `AndroidManifest.xml` and the manifest's `package` attribute was read. An APK whose manifest
  sits after several MB of assets, or that the server refused, was left unread.
- Both servers rate-limited the scan. For the dumps read after that, only APK folders that held a
  catalog package in an already-read dump (`Photos`, `Velvet`, `MetaServices`, ...) were read; each
  of those APKs was still read from that dump, nothing was carried over from another model.
- An `ask` package must be backed by an APK in that dump's own `all_files.txt`: either the APK's
  manifest `package` attribute was read, or (Motorola, TECNO CAMON 20 Pro and the Transsion
  `AppUpdate`/`Boomplay` entries, whose manifests could not be read) a per-package file such as
  `privapp-permissions-<package>.xml` exists AND an APK whose file name matches the app is listed
  (`MotoHelp.apk`, `MotoCare.apk`, `facebook-installer.apk`, ...). A per-package file alone is not
  enough, nor are theme icons, ART `.prof` files, shared permission XMLs, `<feature>` declarations or
  `hiddenapi-whitelist` files: they name apps the build does not ship. Dropped under this rule:
  `com.motorola.livewallpaper` (g22: only a hiddenapi-whitelist XML, no APK), `com.motorola.help`
  (g13/g23: only `MotoHelpfeedback.apk`), and on g34/g54 `com.motorola.help.extlog`,
  `com.motorola.moto`, `com.motorola.dolby.dolbyui` and `com.google.android.apps.safetyhub` (XML
  only, no APK that matches).
- `ask` holds only packages that have a `catalog/packages.json` entry for the phone's brand (or
  `any`) with risk `low` or `care`; `why`/`breaks` are the catalog's English `what`/`breaks` text.
  `expert` entries are left out of documented profiles.
- `never` holds every `tools/protected.py` or `catalog.ROLE_CAPABLE` package the dump shows (APK
  manifest, permission XML, or a core APK listed in `all_files.txt` with a well-known package such as
  `SystemUI.apk`, `Settings.apk`, `GmsCore.apk`, `Dialer.apk`, `BBKLauncher2.apk`, `XLauncher.apk`).
- A dump with fewer than 3 confirmed `ask` packages gets no profile. At most five models per brand.

## Candidates

| Brand | Model | Why picked | Dump | Outcome |
|---|---|---|---|---|
| OPPO | OPPO A17 (CPH2477, Android 12) | Entry-level A-series (2022) sold in Spain; the only dump is the European (EUEX) build. | [dumps/oppo/op56f5](https://dumps.tadiphone.dev/dumps/oppo/op56f5/tree/?h=sys_mssi_64_cn_armv82-user-12-SP1A.210812.016-1667277916601-release-keys--EUEX) | profile `profiles/oppo/oppo-a17.json` (25 ask) |
| OPPO | OPPO A38 (CPH2579, Android 14) | Entry-level A-series (2023) sold in Spain and Latin America. | [Android-Dumps/oppo/OP5759L1](https://gitlab.com/Android-Dumps/oppo/OP5759L1) | profile `profiles/oppo/oppo-a38.json` (26 ask) |
| OPPO | OPPO A58 (CPH2577, Android 14) | Budget A-series (2023) sold in Spain and Latin America. | [dumps/oppo/op574fl1](https://dumps.tadiphone.dev/dumps/oppo/op574fl1/tree/?h=sys_mssi_64_cn_armv82-user-14-UKQ1.230924.001-1702648312726-release-keys--IN) | profile `profiles/oppo/oppo-a58.json` (25 ask) |
| OPPO | OPPO A79 5G (CPH2557, Android 14) | Budget 5G A-series (2023) sold in Spain. | [dumps/oppo/op573dl1](https://dumps.tadiphone.dev/dumps/oppo/op573dl1/tree/?h=sys_mssi_64_cn_armv82-user-14-UKQ1.230924.001-1732872965630-release-keys--ID) | profile `profiles/oppo/oppo-a79-5g.json` (27 ask) |
| OPPO | OPPO A18 / A17k / A57 | Cheap A-series sold in Spain and Latin America. | no dump | skipped: not found in GitLab Android-Dumps or in the non-China builds on dumps.tadiphone.dev. |
| OPPO | OPPO A74 5G (CPH2263, Android 13) | Budget 5G A-series (2021) sold in Spain. | [dumps/oppo/op4f39l1](https://dumps.tadiphone.dev/dumps/oppo/op4f39l1/tree/?h=qssi-user-13-TP1A.220905.001-1730274706104-release-keys--IN) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 0 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| realme | realme 10 (RMX3630, Android 14) | Budget number series (2022) sold in Spain and Latin America. | [dumps/realme/re8ddcl1](https://dumps.tadiphone.dev/dumps/realme/re8ddcl1/tree/?h=sys_mssi_64_cn_armv82-user-14-UKQ1.230924.001-1719915855476-release-keys--ID) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 0 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| realme | realme 8 (RMX3085, Android 13) | Budget number series (2021) sold in Spain and Latin America. | [dumps/realme/rmx3085l1](https://dumps.tadiphone.dev/dumps/realme/rmx3085l1/tree/?h=sys_mssi_64_cn_armv82-user-13-TP1A.220905.001-1691667206253-release-keys--IN) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 0 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| realme | realme 9i (RMX3491, Android 13) | Budget number series (2022) sold in Spain and Latin America. | [dumps/realme/red8c1l1](https://dumps.tadiphone.dev/dumps/realme/red8c1l1/tree/?h=qssi-user-13-TP1A.220905.001-1678794327573-release-keys--IN) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 0 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| realme | realme C11 2021 (RMX3231) / C21 / C25 | Cheap C-series sold in Latin America. | no dump | skipped: no Android 11-14 dump found. |
| realme | realme C35 (RMX3511, Android 13) | Entry-level C-series (2022) sold in Spain and Latin America. | [dumps/realme/re549c](https://dumps.tadiphone.dev/dumps/realme/re549c/tree/?h=ums9230_nico_Natv_vf-user-13-TP1A.220624.014-1435-release-keys) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 0 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| realme | realme C53 (RMX3760) / Narzo N53 (RMX3761) | Cheap C-series sold in Latin America. | [dump](https://dumps.tadiphone.dev/dumps/realme/re58c2/) | skipped: the only dump is the India-only Narzo N53 build (RMX3761); C53 firmware could differ, and the cap of five realme models was reached. |
| realme | realme C67 (RMX3890, Android 14) | Entry-level C-series (2024) sold in Latin America. | [dumps/realme/re5c91l1](https://dumps.tadiphone.dev/dumps/realme/re5c91l1/tree/?h=qssi-user-14-UKQ1.230917.001-U.R4T2.202503211536-release-keys) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 0 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| vivo | vivo Y02t (V2254, Android 13) | Entry-level Y-series (2023). | [dumps/vivo/v2254](https://dumps.tadiphone.dev/dumps/vivo/v2254/tree/?h=sys_mssi_64_cn-user-13-TP1A.220624.014-eng.compil.20231106.170216-release-keys) | profile `profiles/vivo/vivo-y02t.json` (14 ask) |
| vivo | vivo Y12s (V2026, Android 11) | Entry-level Y-series (2020) sold in Spain and Latin America. | [Android-Dumps/vivo/2026](https://gitlab.com/Android-Dumps/vivo/2026) | profile `profiles/vivo/vivo-y12s.json` (18 ask) |
| vivo | vivo Y15A (V2134, Android 12) | Entry-level Y-series (2021); same board as the Y15s. | [Android-Dumps/vivo/2120](https://gitlab.com/Android-Dumps/vivo/2120) | profile `profiles/vivo/vivo-y15a.json` (15 ask) |
| vivo | vivo Y16 (V2204, Android 12) | Entry-level Y-series (2022) sold in Spain and Latin America. | [dumps/vivo/v2204](https://dumps.tadiphone.dev/dumps/vivo/v2204/tree/?h=full_k65v1_64_bsp-user-12-SP1A.210812.003-compiler02171720-release-keys) | profile `profiles/vivo/vivo-y16.json` (17 ask) |
| vivo | vivo Y20 (V2027, Android 11) | Entry-level Y-series (2020) sold in Spain; European (EEA) fingerprint. | [dumps/vivo/2027](https://dumps.tadiphone.dev/dumps/vivo/2027/tree/?h=qssi-user-11-RP1A.200720.012-eng.compil.20210720.223852-release-keys) | profile `profiles/vivo/vivo-y20.json` (17 ask) |
| TECNO | TECNO Camon 20 Pro 5G (TECNO CK8n, Android 14) | Mid-price Camon line (2023) sold in Latin America. | [dumps/tecno/tecno-ck8n](https://dumps.tadiphone.dev/dumps/tecno/tecno-ck8n/tree/?h=sys_tssi_64_armv82_tecno-user-14-UP1A.231005.007-614108-release-keys) | profile `profiles/tecno/tecno-camon-20-pro-5g.json` (3 ask) |
| TECNO | TECNO Spark 10 5G (TECNO KI8, Android 13) | Entry-level 5G Spark (2023). | [Android-Dumps/tecno/TECNO-KI8](https://gitlab.com/Android-Dumps/tecno/TECNO-KI8) | profile `profiles/tecno/tecno-spark-10-5g.json` (27 ask) |
| TECNO | TECNO KI5n, KG6k, LH8n | Other TECNO dumps in the archive. | [archive](https://dumps.tadiphone.dev/?q=tecno) | skipped: KI5n and KG6k marketing names could not be confirmed; LH8n is the POVA 5 Pro 5G, not a cheap model; cap of five TECNO models reached. |
| TECNO | TECNO Spark 10 Pro (TECNO KI7, Android 13) | Entry-level Spark series (2023) sold in Latin America. | [dumps/tecno/tecno-ki7](https://dumps.tadiphone.dev/dumps/tecno/tecno-ki7/tree/?h=sys_tssi_64_armv82_tecno-user-13-TP1A.220624.014-680176-release-keys) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 2 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| TECNO | TECNO Spark 10C (KI5k), Spark 20C (BG7), Spark Go 2024 (BG6) | Cheapest Spark models in Latin America. | no dump | skipped: not found in GitLab Android-Dumps or in the non-China builds on dumps.tadiphone.dev. |
| TECNO | TECNO Spark 20 (TECNO KJ5, Android 13) | Entry-level Spark series (2023) sold in Latin America. | [dumps/tecno/tecno-kj5](https://dumps.tadiphone.dev/dumps/tecno/tecno-kj5/tree/?h=sys_tssi_64_tecno-user-13-TP1A.220624.014-798204-release-keys) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 1 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| TECNO | TECNO Spark Go 2023 (TECNO BF7n, Android 12) | Lowest-price Spark Go line (2023). | [dumps/tecno/tecno-bf7n](https://dumps.tadiphone.dev/dumps/tecno/tecno-bf7n/tree/?h=sys_tssi_64_tecno-user-12-SP1A.210812.016-303456-release-keys) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 2 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| Infinix | Infinix Hot 20 (Infinix X6826, Android 12) | Budget Hot line (2022) sold in Latin America. | [dumps/infinix/infinix-x6826](https://dumps.tadiphone.dev/dumps/infinix/infinix-x6826/tree/?h=sys_tssi_64_infinix-user-12-SP1A.210812.016-272605-release-keys) | profile `profiles/infinix/infinix-hot-20.json` (29 ask) |
| Infinix | Infinix Hot 20S (Infinix X6827, Android 12) | Budget Hot line (2022). | [dumps/infinix/infinix-x6827](https://dumps.tadiphone.dev/dumps/infinix/infinix-x6827/tree/?h=sys_tssi_64_infinix-user-12-SP1A.210812.016-528988-release-keys) | profile `profiles/infinix/infinix-hot-20s.json` (32 ask) |
| Infinix | Infinix Smart 7 (Infinix X6515, Android 12) | Lowest-price Smart line (2023) sold in Latin America. | [dumps/infinix/infinix-x6515](https://dumps.tadiphone.dev/dumps/infinix/infinix-x6515/tree/?h=sys_tssi_64_infinix-user-12-SP1A.210812.016-196998-release-keys) | profile `profiles/infinix/infinix-smart-7.json` (31 ask) |
| Infinix | Infinix Hot 40i (Infinix X6528, Android 13) | Budget Hot line (2023) sold in Latin America (X6528B is the Brazilian variant). | [dumps/infinix/infinix-x6528](https://dumps.tadiphone.dev/dumps/infinix/infinix-x6528/tree/?h=X6528-user-13-TP1A.220624.014-472-release-keys) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 2 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| Infinix | Infinix Smart 8 (X6525B) | Cheapest Infinix in Latin America. | [dump](https://dumps.tadiphone.dev/dumps/infinix/infinix-x6525b/) | skipped: public listings disagree on whether X6525B is the Smart 8 or the Smart 8 Pro. |
| Infinix | Infinix Smart 9 (Infinix X6532, Android 14) | Lowest-price Smart line (2024). | [dumps/infinix/infinix-x6532](https://dumps.tadiphone.dev/dumps/infinix/infinix-x6532/tree/?h=sys_tssi_32_ago_infinix-user-14-UP1A.231005.007-683107-release-keys) | skipped: the dump is valid, but its APK manifests could not be read: dumps.tadiphone.dev refused connections from 14:00 to past 15:25 on 2026-11-30. Without them only 1 catalog package(s) are confirmed (all_files.txt alone), below the 3 a profile needs. Retry the manifest scan, then rebuild. |
| Honor | Honor 200 / 400 / Magic series (eli, elp, ptp, rea, ver, sun) | Only Honor dumps with a global (OVS) build. | [archive](https://dumps.tadiphone.dev/?q=honor) | skipped: not cheap phones, and the dumps carry a generic Qualcomm fingerprint with no model; out of scope. |
| Honor | Honor X6 / X6a / X6b, X8 / X8a / X8b, 90 Lite | Best-selling cheap Honor lines in Spain and Latin America. | no dump | skipped: not found (GitLab Android-Dumps has no Honor group; dumps.tadiphone.dev has no dump of these models). |
| Honor | Honor hnrky-m1 dump (model unknown) | Cheap Honor sold in Latin America. | [dump](https://dumps.tadiphone.dev/dumps/honor/hnrky-m1/) | skipped: the dump has only the system partition (179 APKs, no product/preload partition), no README and a generic MediaTek fingerprint (alps/vnd_k65v1_64_bsp), so neither the model nor a device fingerprint can be confirmed. |
| Motorola | Moto E22 (moto e22, Android 12) | Lowest-price moto e (2022) sold in Spain and Latin America. | [dumps/motorola/borag](https://dumps.tadiphone.dev/dumps/motorola/borag/tree/?h=borag-user-12-SOVS32.121-40-2-30355-release-keys) | profile `profiles/motorola/motorola-moto-e22.json` (4 ask) |
| Motorola | Moto G13 / G23 (penangf, Android 14) | Budget moto g (2023) sold in Spain and Latin America; both share codename penangf. | [dumps/motorola/penangf](https://dumps.tadiphone.dev/dumps/motorola/penangf/tree/?h=penangf_g-user-14-UHA34.29-10-183-release-keys) | profile `profiles/motorola/motorola-moto-g13-g23.json` (5 ask) |
| Motorola | Moto G22 (moto g22, Android 12) | Budget moto g (2022) sold in Spain and Latin America. | [dumps/motorola/hawaiip](https://dumps.tadiphone.dev/dumps/motorola/hawaiip/tree/?h=sys_mssi_64_cn-user-12-STAS32.79-77-28-50-4-77-28-50-4-release-keys) | profile `profiles/motorola/motorola-moto-g22.json` (3 ask) |
| Motorola | Moto G34 5G (moto g34 5G, Android 14) | Budget 5G moto g (2024) sold in Spain and Latin America. | [dumps/motorola/fogos](https://dumps.tadiphone.dev/dumps/motorola/fogos/tree/?h=user-14-U1UGS34.23-110-2-1-ac445f-release-keys) | profile `profiles/motorola/motorola-moto-g34-5g.json` (19 ask) |
| Motorola | Moto G54 5G (moto g54 5G, Android 14) | In Counterpoint's Q2 2024 Latin America top 10. | [dumps/motorola/cancunf](https://dumps.tadiphone.dev/dumps/motorola/cancunf/tree/?h=user-14-U1TDJ34.100-9ea96d-release-keys) | profile `profiles/motorola/motorola-moto-g54-5g.json` (17 ask) |
| Motorola | Moto E32s (moto e32(s), Android 12) | Lowest-price moto e (2022). | [dumps/motorola/hawaiipl](https://dumps.tadiphone.dev/dumps/motorola/hawaiipl/tree/?h=sys_mssi_64_cn-user-12-STC32.60-52-52-release-keys) | skipped: cap of five Motorola models reached (the dump was inventoried; no profile written). |
| Motorola | Moto G32 (moto g32, Android 13) | Budget moto g (2022) sold in Spain and Latin America. | [dumps/motorola/devon](https://dumps.tadiphone.dev/dumps/motorola/devon/tree/?h=user-13-T2SN33.73-22-3-8d297-release-keys) | skipped: cap of five Motorola models reached (the dump was inventoried; no profile written). |
| Motorola | moto g04 / g24 / e14 | In Counterpoint's Q2 2024 Latin America top 10 (g04, g24). | no dump | skipped: no dump identified for these models (the g24 codename fogorow has no public dump). |
| Motorola | moto g15 (lamu) | Counterpoint's 2025 Latin America ranking places it third. | [dump](https://dumps.tadiphone.dev/dumps/motorola/lamu/) | skipped: only an Android 15 dump; Android 11-14 dumps were preferred and the cap of five Motorola models was reached. Candidate for a later wave. |

## Evidence

The dump path behind each `ask` package. Paths are relative to the dump root.

### `profiles/oppo/oppo-a17.json`

- `com.facebook.appmanager`: `my_bigball/app/Facebook-appmanager/Facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.katana`: `my_bigball/del-app-pre/Facebook/Facebook.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `my_bigball/priv-app/Facebook-services/Facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `my_bigball/priv-app/Facebook-installer/Facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.apps.magazines`: `my_bigball/del-app-pre/Google_News/Google_News.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `my_bigball/del-app-pre/Duo_del/Duo.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `my_bigball/del-app-pre/YTMusic_del/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.keep`: `my_bigball/app/Keep/Keep.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `my_heytap/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.ar.lens`: `my_bigball/app/Google_Lens/Google_Lens.apk (AndroidManifest.xml package)`
- `com.android.chrome`: `my_heytap/app/Chrome/Chrome.apk (AndroidManifest.xml package)`
- `com.coloros.alarmclock`: `my_stock/app/Clock/Clock.apk (AndroidManifest.xml package)`
- `com.coloros.compass2`: `my_stock/app/OppoCompass2/OppoCompass2.apk (AndroidManifest.xml package)`
- `com.coloros.karaoke`: `my_stock/app/Karaoke/Karaoke.apk (AndroidManifest.xml package)`
- `com.coloros.soundrecorder`: `my_stock/app/NewSoundRecorder/NewSoundRecorder.apk (AndroidManifest.xml package)`
- `com.google.android.apps.docs`: `my_bigball/del-app-pre/Drive_del/Drive.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `my_bigball/app/Google_AssistantShell/Google_AssistantShell.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `my_heytap/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `my_bigball/priv-app/Google_Files/Google_Files.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `my_bigball/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `my_heytap/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `my_heytap/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.onetimeinitializer`: `my_heytap/priv-app/GoogleOneTimeInitializer/GoogleOneTimeInitializer.apk (AndroidManifest.xml package)`
- `com.google.android.partnersetup`: `my_heytap/priv-app/GooglePartnerSetup/GooglePartnerSetup.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `my_heytap/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`

### `profiles/oppo/oppo-a38.json`

- `com.facebook.appmanager`: `my_bigball/app/Facebook-appmanager/Facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.katana`: `my_bigball/del-app-pre/Facebook/Facebook.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `my_bigball/priv-app/Facebook-services/Facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `my_bigball/priv-app/Facebook-installer/Facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `my_bigball/del-app-pre/Meet_del/Meet.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `my_bigball/del-app-pre/YTMusic_del/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.keep`: `my_bigball/app/Keep/Keep.apk (AndroidManifest.xml package)`
- `com.google.android.videos`: `my_bigball/del-app-pre/Videos_del/Videos.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `my_heytap/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.ar.lens`: `my_bigball/app/Google_Lens/Google_Lens.apk (AndroidManifest.xml package)`
- `com.android.chrome`: `my_heytap/app/Chrome/Chrome.apk (AndroidManifest.xml package)`
- `com.google.android.accessibility.switchaccess`: `my_heytap/app/SwitchAccess/SwitchAccess.apk (AndroidManifest.xml package)`
- `com.google.android.apps.docs`: `my_bigball/del-app-pre/Drive_del/Drive.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `my_bigball/app/Google_AssistantShell/Google_AssistantShell.apk (AndroidManifest.xml package)`
- `com.google.android.apps.healthdata`: `my_bigball/priv-app/Google_HealthConnect/Google_HealthConnect.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `my_heytap/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `my_bigball/priv-app/Google_Files/Google_Files.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `my_bigball/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.apps.restore`: `my_heytap/priv-app/GoogleRestore/GoogleRestore.apk (AndroidManifest.xml package)`
- `com.google.android.apps.walletnfcrel`: `my_bigball/app/Google_Wallet/Google_Wallet.apk (AndroidManifest.xml package)`
- `com.google.android.calendar`: `my_bigball/app/CalendarGoogle/CalendarGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `my_heytap/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `my_heytap/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.onetimeinitializer`: `my_heytap/priv-app/GoogleOneTimeInitializer/GoogleOneTimeInitializer.apk (AndroidManifest.xml package)`
- `com.google.android.partnersetup`: `my_heytap/priv-app/GooglePartnerSetup/GooglePartnerSetup.apk (AndroidManifest.xml package)`
- `com.oplus.vip`: `my_stock/priv-app/KeKeUserCenter/KeKeUserCenter.apk (AndroidManifest.xml package)`

### `profiles/oppo/oppo-a58.json`

- `com.facebook.appmanager`: `my_bigball/app/Facebook-appmanager/Facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.katana`: `my_bigball/del-app-pre/Facebook/Facebook.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `my_bigball/priv-app/Facebook-services/Facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `my_bigball/priv-app/Facebook-installer/Facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `my_bigball/del-app-pre/Meet_del/Meet.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `my_bigball/del-app-pre/YTMusic_del/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.keep`: `my_bigball/app/Keep/Keep.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `my_heytap/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.ar.lens`: `my_bigball/app/Google_Lens/Google_Lens.apk (AndroidManifest.xml package)`
- `com.microsoft.appmanager`: `my_stock/priv-app/LinktoWindows/LinktoWindows.apk (AndroidManifest.xml package)`
- `com.android.chrome`: `my_heytap/app/Chrome/Chrome.apk (AndroidManifest.xml package)`
- `com.google.android.accessibility.switchaccess`: `my_heytap/app/SwitchAccess/SwitchAccess.apk (AndroidManifest.xml package)`
- `com.google.android.apps.docs`: `my_bigball/del-app-pre/Drive_del/Drive.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `my_bigball/app/Google_AssistantShell/Google_AssistantShell.apk (AndroidManifest.xml package)`
- `com.google.android.apps.healthdata`: `my_bigball/priv-app/Google_HealthConnect/Google_HealthConnect.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `my_heytap/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `my_bigball/priv-app/Google_Files/Google_Files.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `my_bigball/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `my_heytap/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `my_heytap/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.onetimeinitializer`: `my_heytap/priv-app/GoogleOneTimeInitializer/GoogleOneTimeInitializer.apk (AndroidManifest.xml package)`
- `com.google.android.partnersetup`: `my_heytap/priv-app/GooglePartnerSetup/GooglePartnerSetup.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `my_heytap/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.microsoft.deviceintegrationservice`: `my_stock/priv-app/DeviceIntegrationService/DeviceIntegrationService.apk (AndroidManifest.xml package)`
- `com.oplus.vip`: `my_stock/priv-app/KeKeUserCenter/KeKeUserCenter.apk (AndroidManifest.xml package)`

### `profiles/oppo/oppo-a79-5g.json`

- `com.facebook.appmanager`: `my_bigball/app/Facebook-appmanager/Facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.katana`: `my_bigball/del-app-pre/Facebook/Facebook.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `my_bigball/priv-app/Facebook-services/Facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `my_bigball/priv-app/Facebook-installer/Facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `my_bigball/del-app-pre/Meet_del/Meet.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `my_bigball/del-app-pre/YTMusic_del/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.keep`: `my_bigball/app/Keep/Keep.apk (AndroidManifest.xml package)`
- `com.google.android.videos`: `my_bigball/del-app-pre/Videos_del/Videos.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `my_heytap/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.ar.lens`: `my_bigball/app/Google_Lens/Google_Lens.apk (AndroidManifest.xml package)`
- `com.android.chrome`: `my_heytap/app/Chrome/Chrome.apk (AndroidManifest.xml package)`
- `com.google.android.accessibility.switchaccess`: `my_heytap/app/SwitchAccess/SwitchAccess.apk (AndroidManifest.xml package)`
- `com.google.android.apps.docs`: `my_bigball/del-app-pre/Drive_del/Drive.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `my_bigball/app/Google_AssistantShell/Google_AssistantShell.apk (AndroidManifest.xml package)`
- `com.google.android.apps.healthdata`: `my_bigball/priv-app/Google_HealthConnect/Google_HealthConnect.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `my_heytap/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `my_bigball/priv-app/Google_Files/Google_Files.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `my_bigball/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.apps.restore`: `my_heytap/priv-app/GoogleRestore/GoogleRestore.apk (AndroidManifest.xml package)`
- `com.google.android.apps.walletnfcrel`: `my_bigball/app/Google_Wallet/Google_Wallet.apk (AndroidManifest.xml package)`
- `com.google.android.calendar`: `my_bigball/app/CalendarGoogle/CalendarGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `my_heytap/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `my_heytap/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.onetimeinitializer`: `my_heytap/priv-app/GoogleOneTimeInitializer/GoogleOneTimeInitializer.apk (AndroidManifest.xml package)`
- `com.google.android.partnersetup`: `my_heytap/priv-app/GooglePartnerSetup/GooglePartnerSetup.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `my_heytap/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.oplus.vip`: `my_stock/priv-app/KeKeUserCenter/KeKeUserCenter.apk (AndroidManifest.xml package)`

### `profiles/vivo/vivo-y20.json`

- `com.facebook.appmanager`: `system/system/app/facebook-appmanager/facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `system/system/priv-app/facebook-services/facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `system/system/priv-app/facebook-installer/facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system/system/system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.keep`: `system/system/product/app/Keep/Keep.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `system/system/product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.ar.lens`: `system/system/app/GoogleLens/GoogleLens.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `system/system/product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `system/system/product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `system/system/product/app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `system/system/product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.apps.restore`: `system/system/product/priv-app/GoogleRestore/GoogleRestore.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `system/system/product/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.vivo.calculator`: `system/system/app/Calculator/Calculator.apk (AndroidManifest.xml package)`
- `com.vivo.compass`: `system/system/app/Compass/Compass.apk (AndroidManifest.xml package)`
- `com.vivo.soundrecorder`: `system/system/app/BBKSoundRecorder/BBKSoundRecorder.apk (AndroidManifest.xml package)`
- `com.vivo.website.gdpr`: `system/system/app/VivoWebsite/VivoWebsite.apk (AndroidManifest.xml package)`

### `profiles/vivo/vivo-y16.json`

- `com.facebook.appmanager`: `system/system/app/facebook-appmanager/facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `system/system/priv-app/facebook-services/facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `system/system/priv-app/facebook-installer/facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `product/app/Duo/Duo.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system/system/system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.ar.lens`: `system/system/app/GoogleLens/GoogleLens.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `product/app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `product/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `product/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `product/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.vivo.calculator`: `system/system/app/Calculator/Calculator.apk (AndroidManifest.xml package)`
- `com.vivo.compass`: `system/system/app/Compass/Compass.apk (AndroidManifest.xml package)`
- `com.vivo.widgetweather`: `system/system/app/BBKWidgetWeather/BBKWidgetWeather.apk (AndroidManifest.xml package)`

### `profiles/vivo/vivo-y02t.json`

- `com.facebook.appmanager`: `system/system/app/facebook-appmanager/facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `system/system/priv-app/facebook-services/facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `system/system/priv-app/facebook-installer/facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system/system/system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `product/app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `product/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `product/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `product/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.vivo.calculator`: `system/system/app/Calculator/Calculator.apk (AndroidManifest.xml package)`
- `com.vivo.compass`: `system/system/app/Compass/Compass.apk (AndroidManifest.xml package)`

### `profiles/vivo/vivo-y12s.json`

- `com.facebook.appmanager`: `system/system/app/facebook-appmanager/facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `system/system/priv-app/facebook-services/facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `system/system/priv-app/facebook-installer/facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `product/app/Duo/Duo.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `product/app/YTMusic/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system/system/system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.keep`: `product/app/Keep/Keep.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.ar.lens`: `system/system/app/GoogleLens/GoogleLens.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `product/app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.apps.restore`: `product/priv-app/GoogleRestore/GoogleRestore.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `product/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.vivo.calculator`: `system/system/app/Calculator/Calculator.apk (AndroidManifest.xml package)`
- `com.vivo.compass`: `system/system/app/Compass/Compass.apk (AndroidManifest.xml package)`
- `com.vivo.soundrecorder`: `system/system/app/BBKSoundRecorder/BBKSoundRecorder.apk (AndroidManifest.xml package)`

### `profiles/vivo/vivo-y15a.json`

- `com.facebook.appmanager`: `system/system/app/facebook-appmanager/facebook-appmanager.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `system/system/priv-app/facebook-services/facebook-services.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `system/system/priv-app/facebook-installer/facebook-installer.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `product/app/Duo/Duo.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system/system/system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.google.ar.lens`: `system/system/app/GoogleLens/GoogleLens.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `product/app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `product/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `product/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `product/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.vivo.compass`: `system/system/app/Compass/Compass.apk (AndroidManifest.xml package)`

### `profiles/tecno/tecno-camon-20-pro-5g.json`

- `com.transsion.cloudserver`: `system_ext/priv-app/CloudServer/CloudServer.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/com.transsion.cloudserver.xml`
- `com.transsion.plat.appupdate`: `system_ext/priv-app/AppUpdate/AppUpdate.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/com.transsion.plat.appupdate.xml`
- `tech.palm.find`: `system_ext/priv-app/TranPalmFind/TranPalmFind.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/tech.palm.find.xml`

### `profiles/tecno/tecno-spark-10-5g.json`

- `com.afmobi.boomplayer`: `product/operator/app/Boomplay/Boomplay.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/transsion_prebuilt/com.afmobi.boomplayer.txt`
- `com.facebook.appmanager`: `product/app/MetaAppManager/MetaAppManager.apk (AndroidManifest.xml package)`
- `com.facebook.katana`: `product/operator/app/FacebookStub/FacebookStub.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `product/priv-app/MetaServices/MetaServices.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `product/priv-app/MetaAppInstaller/MetaAppInstaller.apk (AndroidManifest.xml package)`
- `com.funbase.xradio`: `system_ext/app/FM_FunBase/FM_FunBase.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `product/operator/app/Duo/Duo.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `product/app/YTMusic/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.zhiliaoapp.musically`: `product/operator/app/TikTokzhiliao/TikTokzhiliao.apk (AndroidManifest.xml package)`
- `net.bat.store`: `product/priv-app/AHAGames/AHAGames.apk (AndroidManifest.xml package)`
- `com.android.chrome`: `product/app/Chrome/Chrome.apk (AndroidManifest.xml package)`
- `com.google.android.apps.docs`: `product/operator/app/Drive/Drive.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `product/priv-app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `product/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `product/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.idea.questionnaire`: `system_ext/app/OS_questionnaire/OS_questionnaire.apk (AndroidManifest.xml package)`
- `com.rlk.weathers`: `system_ext/app/Weather/Weather.apk (AndroidManifest.xml package)`
- `com.transsion.calculator`: `system_ext/app/TranssionCalculator/TranssionCalculator.apk (AndroidManifest.xml package)`
- `com.transsion.compass`: `product/operator/app/TranCompassApk/TranCompassApk.apk (AndroidManifest.xml package)`
- `com.transsion.notebook`: `system_ext/app/TranssionNote/TranssionNote.apk (AndroidManifest.xml package)`
- `com.transsion.plat.appupdate`: `system_ext/priv-app/AppUpdate/AppUpdate.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/com.transsion.plat.appupdate.xml`
- `com.transsion.soundrecorder`: `system_ext/app/TranssionSoundRecorder/TranssionSoundRecorder.apk (AndroidManifest.xml package)`

### `profiles/infinix/infinix-smart-7.json`

- `com.afmobi.boomplayer`: `product/operator/app/Boomplay/Boomplay.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/transsion_prebuilt/com.afmobi.boomplayer.txt`
- `com.facebook.appmanager`: `product/app/MetaAppManager/MetaAppManager.apk (AndroidManifest.xml package)`
- `com.facebook.katana`: `product/operator/app/FacebookStub/FacebookStub.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `product/priv-app/MetaServices/MetaServices.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `product/priv-app/MetaAppInstaller/MetaAppInstaller.apk (AndroidManifest.xml package)`
- `com.funbase.xradio`: `system_ext/app/FM_FunBase/FM_FunBase.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `product/operator/app/Duo/Duo.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `product/app/YTMusic/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.instagram.android`: `product/operator/app/Instagram/Instagram.apk (AndroidManifest.xml package)`
- `com.transsion.magazineservice.xos`: `system_ext/app/MagazineService/MagazineService.apk (AndroidManifest.xml package)`
- `net.bat.store`: `product/priv-app/AHAGames/AHAGames.apk (AndroidManifest.xml package)`
- `com.android.chrome`: `product/app/Chrome/Chrome.apk (AndroidManifest.xml package)`
- `com.google.android.apps.docs`: `product/operator/app/Drive/Drive.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `product/priv-app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.apps.turbo`: `product/priv-app/Turbo/Turbo.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `product/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `product/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `product/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.idea.questionnaire`: `system_ext/app/OS_questionnaire/OS_questionnaire.apk (AndroidManifest.xml package)`
- `com.rlk.weathers`: `system_ext/app/Weather/Weather.apk (AndroidManifest.xml package)`
- `com.transsion.calculator`: `system_ext/app/TranssionCalculator/TranssionCalculator.apk (AndroidManifest.xml package)`
- `com.transsion.filemanagerx`: `system_ext/app/OSFileManager/OSFileManager.apk (AndroidManifest.xml package)`
- `com.transsion.letswitch`: `system_ext/app/LetsSwitch/LetsSwitch.apk (AndroidManifest.xml package)`
- `com.transsion.notebook`: `system_ext/app/TranssionNote/TranssionNote.apk (AndroidManifest.xml package)`
- `com.transsion.plat.appupdate`: `system_ext/priv-app/AppUpdate/AppUpdate.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/com.transsion.plat.appupdate.xml`
- `com.transsion.soundrecorder`: `system_ext/app/TranssionSoundRecorder/TranssionSoundRecorder.apk (AndroidManifest.xml package)`

### `profiles/infinix/infinix-hot-20.json`

- `com.afmobi.boomplayer`: `product/operator/app/Boomplay/Boomplay.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/transsion_prebuilt/com.afmobi.boomplayer.txt`
- `com.facebook.appmanager`: `product/app/MetaAppManager/MetaAppManager.apk (AndroidManifest.xml package)`
- `com.facebook.katana`: `product/operator/app/FacebookStub/FacebookStub.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `product/priv-app/MetaServices/MetaServices.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `product/priv-app/MetaAppInstaller/MetaAppInstaller.apk (AndroidManifest.xml package)`
- `com.funbase.xradio`: `system_ext/app/FM_FunBase/FM_FunBase.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `product/operator/app/Duo/Duo.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `product/app/YTMusic/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.instagram.android`: `product/operator/app/Instagram/Instagram.apk (AndroidManifest.xml package)`
- `com.transsion.magazineservice.xos`: `system_ext/app/MagazineService/MagazineService.apk (AndroidManifest.xml package)`
- `com.zhiliaoapp.musically`: `product/operator/app/TikTokzhiliao/TikTokzhiliao.apk (AndroidManifest.xml package)`
- `net.bat.store`: `product/priv-app/AHAGames/AHAGames.apk (AndroidManifest.xml package)`
- `com.android.chrome`: `product/app/Chrome/Chrome.apk (AndroidManifest.xml package)`
- `com.google.android.apps.docs`: `product/operator/app/Drive/Drive.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `product/priv-app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `product/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `product/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.idea.questionnaire`: `system_ext/app/OS_questionnaire/OS_questionnaire.apk (AndroidManifest.xml package)`
- `com.rlk.weathers`: `system_ext/app/Weather/Weather.apk (AndroidManifest.xml package)`
- `com.transsion.calculator`: `system_ext/app/TranssionCalculator/TranssionCalculator.apk (AndroidManifest.xml package)`
- `com.transsion.compass`: `product/operator/app/TranCompassApk/TranCompassApk.apk (AndroidManifest.xml package)`
- `com.transsion.notebook`: `system_ext/app/TranssionNote/TranssionNote.apk (AndroidManifest.xml package)`
- `com.transsion.plat.appupdate`: `system_ext/priv-app/AppUpdate/AppUpdate.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/com.transsion.plat.appupdate.xml`
- `com.transsion.soundrecorder`: `system_ext/app/TranssionSoundRecorder/TranssionSoundRecorder.apk (AndroidManifest.xml package)`

### `profiles/infinix/infinix-hot-20s.json`

- `com.afmobi.boomplayer`: `product/operator/app/Boomplay/Boomplay.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/transsion_prebuilt/com.afmobi.boomplayer.txt`
- `com.facebook.appmanager`: `product/app/MetaAppManager/MetaAppManager.apk (AndroidManifest.xml package)`
- `com.facebook.katana`: `product/operator/app/FacebookStub/FacebookStub.apk (AndroidManifest.xml package)`
- `com.facebook.services`: `product/priv-app/MetaServices/MetaServices.apk (AndroidManifest.xml package)`
- `com.facebook.system`: `product/priv-app/MetaAppInstaller/MetaAppInstaller.apk (AndroidManifest.xml package)`
- `com.funbase.xradio`: `system_ext/app/FM_FunBase/FM_FunBase.apk (AndroidManifest.xml package)`
- `com.google.android.apps.tachyon`: `product/operator/app/Duo/Duo.apk (AndroidManifest.xml package)`
- `com.google.android.apps.youtube.music`: `product/app/YTMusic/YTMusic.apk (AndroidManifest.xml package)`
- `com.google.android.feedback`: `system_ext/priv-app/GoogleFeedback/GoogleFeedback.apk (AndroidManifest.xml package)`
- `com.google.android.youtube`: `product/app/YouTube/YouTube.apk (AndroidManifest.xml package)`
- `com.instagram.android`: `product/operator/app/Instagram/Instagram.apk (AndroidManifest.xml package)`
- `com.transsion.magazineservice.xos`: `system_ext/app/MagazineService/MagazineService.apk (AndroidManifest.xml package)`
- `com.zhiliaoapp.musically`: `product/operator/app/TikTokzhiliao/TikTokzhiliao.apk (AndroidManifest.xml package)`
- `com.android.chrome`: `product/app/Chrome/Chrome.apk (AndroidManifest.xml package)`
- `com.google.android.apps.docs`: `product/operator/app/Drive/Drive.apk (AndroidManifest.xml package)`
- `com.google.android.apps.googleassistant`: `product/app/GoogleAssistant/GoogleAssistant.apk (AndroidManifest.xml package)`
- `com.google.android.apps.maps`: `product/app/Maps/Maps.apk (AndroidManifest.xml package)`
- `com.google.android.apps.nbu.files`: `product/priv-app/FilesGoogle/FilesGoogle.apk (AndroidManifest.xml package)`
- `com.google.android.apps.photos`: `product/app/Photos/Photos.apk (AndroidManifest.xml package)`
- `com.google.android.apps.turbo`: `product/priv-app/Turbo/Turbo.apk (AndroidManifest.xml package)`
- `com.google.android.gm`: `product/app/Gmail2/Gmail2.apk (AndroidManifest.xml package)`
- `com.google.android.googlequicksearchbox`: `product/priv-app/Velvet/Velvet.apk (AndroidManifest.xml package)`
- `com.google.android.projection.gearhead`: `product/priv-app/AndroidAutoStub/AndroidAutoStub.apk (AndroidManifest.xml package)`
- `com.idea.questionnaire`: `system_ext/app/OS_questionnaire/OS_questionnaire.apk (AndroidManifest.xml package)`
- `com.rlk.weathers`: `system_ext/app/Weather/Weather.apk (AndroidManifest.xml package)`
- `com.transsion.calculator`: `system_ext/app/TranssionCalculator/TranssionCalculator.apk (AndroidManifest.xml package)`
- `com.transsion.compass`: `product/operator/app/TranCompassApk/TranCompassApk.apk (AndroidManifest.xml package)`
- `com.transsion.filemanagerx`: `system_ext/app/OSFileManager/OSFileManager.apk (AndroidManifest.xml package)`
- `com.transsion.letswitch`: `system_ext/app/LetsSwitch/LetsSwitch.apk (AndroidManifest.xml package)`
- `com.transsion.notebook`: `system_ext/app/TranssionNote/TranssionNote.apk (AndroidManifest.xml package)`
- `com.transsion.plat.appupdate`: `system_ext/priv-app/AppUpdate/AppUpdate.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/com.transsion.plat.appupdate.xml`
- `com.transsion.soundrecorder`: `system_ext/app/TranssionSoundRecorder/TranssionSoundRecorder.apk (AndroidManifest.xml package)`

### `profiles/motorola/motorola-moto-g22.json`

- `com.motorola.help`: `system/system/priv-app/MotoHelp/MotoHelp.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/com.motorola.help.xml`
- `com.motorola.demo`: `system/system/system_ext/priv-app/DemoMode/DemoMode.apk` (APK listed; matched to the package by file name, manifest not read), with `system/system/system_ext/etc/permissions/privapp-permissions-com.motorola.demo.xml`
- `com.motorola.motocare`: `system/system/system_ext/priv-app/MotoCare/MotoCare.apk` (APK listed; matched to the package by file name, manifest not read), with `system/system/system_ext/etc/permissions/privapp-permissions-com.motorola.motocare.xml`

### `profiles/motorola/motorola-moto-e22.json`

- `com.motorola.help`: `system/system/priv-app/MotoHelp/MotoHelp.apk` (APK listed; matched to the package by file name, manifest not read), with `system/system/etc/permissions/com.motorola.help.xml`
- `com.motorola.demo`: `system/system/system_ext/priv-app/DemoMode/DemoMode.apk` (APK listed; matched to the package by file name, manifest not read), with `system/system/system_ext/etc/permissions/privapp-permissions-com.motorola.demo.xml`
- `com.motorola.livewallpaper`: `system/system/system_ext/priv-app/MotoLiveWallpaper3/MotoLiveWallpaper3.apk` (APK listed; matched to the package by file name, manifest not read), with `system/system/system_ext/etc/sysconfig/hiddenapi-whitelist-com.motorola.livewallpaper.xml`
- `com.motorola.motocare`: `system/system/system_ext/priv-app/MotoCare/MotoCare.apk` (APK listed; matched to the package by file name, manifest not read), with `system/system/system_ext/etc/permissions/privapp-permissions-com.motorola.motocare.xml`

### `profiles/motorola/motorola-moto-g34-5g.json`

- `com.facebook.appmanager`: `product/app/facebook-appmanager/facebook-appmanager.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.facebook.appmanager.xml`
- `com.facebook.katana`: `product/preinstall/facebook/facebook.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/afw-com.facebook.katana.xml`
- `com.facebook.services`: `product/priv-app/facebook-services/facebook-services.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/enable-disable-packages/enable-disable-com.facebook.services.xml`
- `com.facebook.system`: `product/priv-app/facebook-installer/facebook-installer.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/enable-disable-packages/enable-disable-com.facebook.system.xml`
- `com.glance.lockscreenM`: `product/priv-app/GlanceMotorola/GlanceMotorola.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.glance.lockscreenM.xml`
- `com.motorola.help`: `product/priv-app/MotoHelp/MotoHelp.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/com.motorola.help.xml`
- `com.motorola.actions`: `product/priv-app/MotoActions/MotoActions.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.motorola.actions.xml`
- `com.motorola.aiservices`: `product/priv-app/AiServices/AiServices.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/com.motorola.aiservices.xml`
- `com.motorola.bug2go`: `system_ext/priv-app/Bug2GoStub/Bug2GoStub.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.bug2go.xml`
- `com.motorola.demo`: `system_ext/priv-app/DemoMode/DemoMode.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.demo.xml`
- `com.motorola.freeform`: `system_ext/priv-app/MotoFreeForm/MotoFreeForm.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/com.motorola.freeform.xml`
- `com.motorola.gamemode`: `product/priv-app/GameMode/GameMode.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.motorola.gamemode.xml`
- `com.motorola.livewallpaper`: `system_ext/priv-app/MotoLiveWallpaper3/MotoLiveWallpaper3.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/enable-disable-packages/enable-disable-com.motorola.livewallpaper.xml`
- `com.motorola.mobiledesktop`: `product/priv-app/MotoDesktop/MotoDesktop.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.motorola.mobiledesktop.xml`
- `com.motorola.mobiledesktop.core`: `system_ext/priv-app/MotoDesktopCore/MotoDesktopCore.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/default-permissions/default-permissions-com.motorola.mobiledesktop.core.xml`
- `com.motorola.motcameradesktop`: `system_ext/priv-app/MotCameraDesktop/MotCameraDesktop.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/feature-com.motorola.motcameradesktop.xml`
- `com.motorola.motocare`: `system_ext/priv-app/MotoCare/MotoCare.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.motocare.xml`
- `com.motorola.screenshoteditor`: `product/priv-app/MotoScreenshotEditor/MotoScreenshotEditor.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/enable-disable-packages/enable-disable-com.motorola.screenshoteditor.xml`
- `com.orange.update`: `product/priv-app/OrangeUpdates/OrangeUpdates.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.orange.update.xml`

### `profiles/motorola/motorola-moto-g54-5g.json`

- `com.facebook.appmanager`: `product/app/facebook-appmanager/facebook-appmanager.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.facebook.appmanager.xml`
- `com.facebook.katana`: `product/preinstall/facebook/facebook.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/afw-com.facebook.katana.xml`
- `com.facebook.services`: `product/priv-app/facebook-services/facebook-services.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/enable-disable-packages/enable-disable-com.facebook.services.xml`
- `com.facebook.system`: `product/priv-app/facebook-installer/facebook-installer.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/enable-disable-packages/enable-disable-com.facebook.system.xml`
- `com.glance.lockscreenM`: `product/priv-app/GlanceMotorola/GlanceMotorola.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.glance.lockscreenM.xml`
- `com.motorola.help`: `product/priv-app/MotoHelp/MotoHelp.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/com.motorola.help.xml`
- `com.motorola.actions`: `product/priv-app/MotoActions/MotoActions.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.motorola.actions.xml`
- `com.motorola.aiservices`: `product/priv-app/AiServices/AiServices.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/com.motorola.aiservices.xml`
- `com.motorola.bug2go`: `system_ext/priv-app/Bug2GoStub/Bug2GoStub.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.bug2go.xml`
- `com.motorola.demo`: `system_ext/priv-app/DemoMode/DemoMode.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.demo.xml`
- `com.motorola.freeform`: `system_ext/priv-app/MotoFreeForm/MotoFreeForm.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/com.motorola.freeform.xml`
- `com.motorola.gamemode`: `product/priv-app/GameMode/GameMode.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.motorola.gamemode.xml`
- `com.motorola.livewallpaper`: `system_ext/priv-app/MotoLiveWallpaper3/MotoLiveWallpaper3.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/enable-disable-packages/enable-disable-com.motorola.livewallpaper.xml`
- `com.motorola.mobiledesktop.core`: `system_ext/priv-app/MotoDesktopCore/MotoDesktopCore.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/default-permissions/default-permissions-com.motorola.mobiledesktop.core.xml`
- `com.motorola.motcameradesktop`: `system_ext/priv-app/MotCameraDesktop/MotCameraDesktop.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.motcameradesktop.xml`
- `com.motorola.motocare`: `system_ext/priv-app/MotoCare/MotoCare.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.motocare.xml`
- `com.motorola.screenshoteditor`: `product/priv-app/MotoScreenshotEditor/MotoScreenshotEditor.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/enable-disable-packages/enable-disable-com.motorola.screenshoteditor.xml`

### `profiles/motorola/motorola-moto-g13-g23.json`

- `com.glance.lockscreenM`: `system/system/priv-app/GlanceMotorola/GlanceMotorola.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/permissions/feature-com.glance.lockscreenM.xml`
- `com.motorola.demo`: `system_ext/priv-app/DemoMode/DemoMode.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.demo.xml`
- `com.motorola.gamemode`: `product/priv-app/GameMode/GameMode.apk` (APK listed; matched to the package by file name, manifest not read), with `product/etc/default-permissions/default-permissions-com.motorola.gamemode.xml`
- `com.motorola.livewallpaper`: `system_ext/priv-app/MotoLiveWallpaper3/MotoLiveWallpaper3.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/afw-com.motorola.livewallpaper.xml`
- `com.motorola.motocare`: `system_ext/priv-app/MotoCare/MotoCare.apk` (APK listed; matched to the package by file name, manifest not read), with `system_ext/etc/permissions/privapp-permissions-com.motorola.motocare.xml`
