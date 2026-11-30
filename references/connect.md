# Connect: detail for the agent

Open this file from Step 2 of `SKILL.md` when `cleanyourphone connect` did not finish with
`connected`, or the person cannot find a menu. The human guide is `docs/CONNECT.md`; this file is
for you, the agent. Say every step to the person in their language and in plain words.

The phone is ready only when `adb devices -l` shows it as `device`. Never continue on
`unauthorized`, `offline` or "no device".

## Before you start

- The phone is unlocked and stays unlocked while you connect.
- Battery above 30%.
- The person owns the phone. A work phone managed by an employer, MDM or a work profile: stop.
- Wi-Fi: phone and computer on the same Wi-Fi network (no guest network, VPN off).
- USB: a cable that carries data, not a charge-only cable (if the phone charges but the computer
  never sees it, try another cable). In the phone's USB notification choose **File transfer**.

## Developer options, by brand

Usual path: **Settings → About phone → Build number**, tap it **seven times**, enter the PIN if
asked. Then Developer options appears.

| Brand | Where to tap seven times | Where Developer options appears |
|---|---|---|
| Samsung | Settings → About phone → **Software information** → Build number | Bottom of Settings |
| Xiaomi, Redmi, POCO | Settings → About phone → **OS version** / **HyperOS version** (MIUI: **MIUI version**) | Settings → Additional settings |
| OnePlus, OPPO, realme | Settings → **About device → Version** → Build number | Settings → System settings (or Additional settings) |
| Motorola | Settings → About phone → Build number | Settings → System |
| Pixel and most others | Settings → About phone → Build number | Settings → System |

Tell the person not to change anything else in Developer options; only the debugging switches.

## Android version

Settings → About phone → **Android version** (Samsung: Software information; Xiaomi: the
"Android version" line on About phone). Wi-Fi pairing needs **Android 11 or newer**. Android 10 or
older, or "not sure": use USB.

## What each `connect` result means

Every human message ends with a `Next:` line when there is something to do; relay it in plain
words. With `--json` each line is one event `{"event", "message", "next", ...}`.

| Event | What it means | What you do |
|---|---|---|
| `connected` | Done; `adb devices` shows `device`. The JSON event also carries `hints`: a list of `{code, message, next}` (empty for most phones; `xiaomi_security_settings` when Xiaomi's second switch is off). | Go to Step 3. If `hints` is not empty, tell the person its `next` step first. |
| `adb_missing` | No ADB on this computer. | Ask consent, run the printed install command (`install` field), then run `connect` again. |
| `adb_too_old` | ADB older than 31.0.0; Wi-Fi pairing needs 31.0.0+. | Update with the printed command, or use `--usb`. |
| `multiple_devices` | More than one phone is connected. | Ask the person **by model** which phone; then `cleanyourphone --serial <serial> <command>` for every command after (`--serial` goes before the command). |
| `choose_method` | Bare `connect` in a non-interactive shell. | Ask the Android version, then run `--qr` or `--usb`. |
| `qr` / `waiting_scan` | The page with the QR is open (or its file path was printed). | If the output says "Open this file in your browser", see "Wi-Fi with a QR code" below. |
| `paired` | The phone accepted the pairing. | Wait; the connection follows. |
| `mdns_unavailable` | The computer cannot find the phone on Wi-Fi. | Same Wi-Fi, VPN off, no guest network; Windows Firewall can block mDNS. Else `--usb`. |
| `pair_failed` | Pairing did not work. | Keep the phone on the Pair device screen, same Wi-Fi, run `connect --qr` again. |
| `connect_failed` | Paired, but the connection did not open. | Turn Wireless debugging off and on, run `connect --qr` again. |
| `timeout` | Nobody scanned in time (90 s default). After `connect --usb` the event carries `"method": "usb"` and its `next` asks to check the cable, the lock screen and USB debugging. | QR: run the same command again; every run makes a new QR. Offer USB after two tries. USB: relay the `next` step, then run `connect --usb` again. |
| `usb_waiting` | Waiting for a phone on the cable. | Make sure the cable is plugged in and the phone unlocked. |
| `usb_unauthorized` | The phone is asking to allow this computer. | "Look at the phone, tick **Always allow from this computer**, tap **Allow**." |
| `usb_offline` | Connected but not answering. | Unplug, replug, unlock. Then another cable or port. |
| `usb_no_permission` | Linux: no permission for the USB device. | Install the Android udev rules (for example the `android-sdk-platform-tools-common` package), replug. |
| `usb_debugging_off` | The computer sees the phone, USB debugging is off. | Turn on **USB debugging** in Developer options, replug. |
| `usb_driver_missing` | Windows sees the phone but has no driver. | Install the phone maker's USB driver (or the Google USB driver). Never a random "universal ADB" driver. |
| `usb_not_seen` | Nothing on the cable. | Another **data** cable, a USB port directly on the computer (no hub), USB mode **File transfer / MTP**. |
| `code_waiting` / `code_invalid` | Pairing-code path. | See "Pairing code" below. |
| `interrupted` | Stopped with Ctrl-C. | Nothing changed on the phone. |

Exit codes: `0` connected, `2` needs the person, `130` interrupted.

## Wi-Fi with a QR code (Android 11+)

Walk the person there **before** you run the command, one instruction per message:

1. Settings → Developer options → **Wireless debugging**, turn it on. Keep Wi-Fi on.
2. **Tap the words "Wireless debugging"** (not only the switch) to open its detail screen.
3. Tap **Pair device with QR code**. The camera opens.

Then run `cleanyourphone connect --qr`. It opens a page on the computer with the QR and the same
steps (`--lang es` for Spanish; otherwise the system language). The person points the phone at it.
If the phone asks **Allow debugging?**, they tap **Allow**. Agent shells may show output only when
the command ends, so say what to do before running it.

The page is deleted when the command exits. If the output says "Open this file in your browser",
the page could not open by itself. If your shell can run the command in the background, run it that
way and give the person the path while it waits; otherwise use `connect --code` or `connect --usb`.

## Pairing code (fallback when the QR cannot be scanned)

1. On the Wireless debugging detail screen, tap **Pair device with pairing code**. A dialog shows a
   six-digit code and an IP:port. Keep the dialog open: the code expires and its port closes with
   the dialog.
2. Ask the person to type the six digits to you in chat.
3. Pipe them on stdin, never as an argument: `echo <digits> | cleanyourphone connect --code`
   (PowerShell: `"<digits>" | cleanyourphone connect --code`). Do not repeat the code back or write
   it anywhere else.

## Manual pairing (last resort, when `connect` cannot be used)

```bash
adb mdns services
adb pair <ip>:<pairing-port> <six-digit-code>
adb connect <ip>:<connect-port>
```

**Two different ports.** `adb mdns services` lists two services while the pairing dialog is open:

- `_adb-tls-pairing._tcp` is the **pairing** port, shown inside the pairing dialog. Use it with
  `adb pair`.
- `_adb-tls-connect._tcp` is the **connection** port, shown on the main Wireless debugging screen.
  Use it with `adb connect`.

Using the connection port with `adb pair` gives `protocol fault (couldn't read status message)`.

## USB by hand

1. Developer options → **USB debugging** on.
2. Data cable into the computer. Unlock the phone.
3. In the USB notification choose **File transfer / MTP** (or PTP), not "charging only".
4. Accept **Allow USB debugging?** with **Always allow from this computer**.
5. `adb devices -l` must say `device`.

If Windows sees nothing at all, it is a cable, port or driver problem, never a package problem: try
another data cable and a direct port, check Device Manager for **Android**, **ADB Interface** or a
yellow warning sign, install the maker's driver. In Developer options, **Revoke USB debugging
authorisations**, replug and accept again. Restart the server:

```bash
adb kill-server
adb start-server
adb devices -l
```

## Error table

| What you see | What to do |
|---|---|
| `no devices` | Cable, File transfer mode, accept the prompt, or reopen Wireless debugging. |
| `unauthorized` | Unlock the phone, accept **Allow USB debugging?**. If it never appears, revoke authorisations and replug. |
| `offline` | Another cable/port, then `adb kill-server` and `adb start-server`. |
| `more than one device` | Ask which phone by model; `cleanyourphone --serial <serial> <command>`, raw `adb -s <serial> …`, or set `ANDROID_SERIAL`. |
| `protocol fault` on `adb pair` | You used the connection port, or the dialog closed. Reopen the pairing dialog and use its port. |
| `failed to connect` after pairing | Copy the current connection port from the main Wireless debugging screen. |
| `Connection refused` | Turn Wireless debugging off and on, reopen the pairing dialog. |
| mDNS finds nothing | Same Wi-Fi, VPN off, guest network off, Windows Firewall; or type the IP:port by hand. |
| The phone IP changed | Reconnect Wi-Fi and use the new address, not the old one. |
| Android 10 or older | No Wireless debugging pairing. Use USB. |
| Windows sees nothing | Data cable, direct port, File transfer mode, OEM driver. |

The same phone can appear twice over Wi-Fi (an IP and an mDNS name). Pick one serial and use it for
the whole session; do not switch transports in the middle.

`--serial` is a global option: it goes **before** the command (`cleanyourphone --serial <serial>
doctor`); `cleanyourphone doctor --serial <serial>` is rejected. Only `connect` also accepts it
after the command. Raw adb lines take `adb -s <serial> …`.

## Security

ADB can install apps, read logs and change settings. Treat it like a root password: own computer,
own Wi-Fi, Wireless debugging off at the end, revoke authorisations on a shared computer. Never put
a serial, IMEI, IP address or pairing code in a public issue.
