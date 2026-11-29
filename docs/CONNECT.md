# Connect your phone

This guide is for a first-time ADB user. You do not need to understand ADB to follow it. If you are
using an AI agent with the skill, it walks you through this one instruction at a time; this page is
the same route in one place. The agent-side detail (every message and fix) is in
[`references/connect.md`](../references/connect.md).

CleanYourPhone only reads or changes the phone after `adb devices -l` shows `device`. The
`cleanyourphone connect` command (available from CLI 0.4.0) does the connecting for you and explains
problems in plain words. It never changes the phone.

If you are using the Windows app, the same steps apply; the app can find the Wi-Fi endpoint for you.

## Before you start

- Unlock the phone and keep it unlocked while you connect.
- Charge it above 30%.
- Use a phone you own. Do not use a work phone managed by an employer, MDM or a work profile.
- Wi-Fi: the phone and the computer must be on the same Wi-Fi network.
- USB: use a cable that carries data, not a charge-only cable.
- Install Android Platform-Tools (`adb`). If it is missing, `connect` tells you the command.

## Enable Developer options

The menu names vary a little by brand. The usual path is:

1. **Settings → About phone**.
2. Find **Build number**. On Samsung it is under **Software information**. On Xiaomi/Redmi/POCO
   tap the **OS version** or **HyperOS version** instead. On OnePlus it is under **About device →
   Version**.
3. Tap it **seven times**.
4. Enter the phone PIN or pattern if asked. A message says developer mode is enabled.
5. Go back to **Settings → System → Developer options**. On Samsung it may be under **Settings →
   Developer options** directly.

Do not change anything else in Developer options. You only need the debugging switches.

## Option A: Wi-Fi with a QR code (Android 11 or newer)

This is the easiest route: no cable, no codes to type.

1. Open **Developer options → Wireless debugging** and turn it on. Keep Wi-Fi on.
2. **Tap the words "Wireless debugging"**, not only the switch.
3. Tap **Pair device with QR code**. The camera opens.
4. On the computer, run:

   ```bash
   cleanyourphone connect --qr
   ```

   From a checkout of this repository use `python tools/phone.py connect --qr`.
5. A page with a square code opens on the computer. Point the phone's camera at it.
6. If the phone asks **Allow debugging?**, tap **Allow**.

`connect` waits up to 90 seconds (change it with `--timeout`). If it times out, run it again: every
run makes a new code. If the page does not open, `connect` prints the file to open; use
`--no-browser` to only print it, and `--lang es` for a Spanish page.

If the QR cannot be scanned, open **Pair device with pairing code** instead and run
`cleanyourphone connect --code`; it reads the six digits from standard input and keeps them out of
the output.

## Option B: USB

Works on every supported Android version, and is the fallback when Wi-Fi does not.

1. Open **Developer options** and turn on **USB debugging**.
2. Connect the phone to the computer with a data cable and unlock it.
3. If the phone asks what the USB is for, choose **File transfer**. Do not leave it on "charging
   only".
4. When **Allow USB debugging?** appears, tick **Always allow from this computer** and tap **Allow**.
5. Run:

   ```bash
   cleanyourphone connect --usb
   ```

If something is wrong, `connect --usb` says which of these it is and what to do: debugging is off,
the phone has not accepted the computer yet (`unauthorized`), the connection dropped (`offline`), the
cable or port gives no data, Windows needs the maker's USB driver, or the phone is not seen at all.
Typical fixes: another data cable, a USB port directly on the computer, File transfer mode, the
official driver from the phone maker (never a random "universal ADB" driver), and **Revoke USB
debugging authorisations** followed by unplug, replug and accept.

USB was not tested on Android 8-10. If it fails or works there, a report is welcome at
<https://github.com/jparedesDS/cleanyourphone/issues>.

## Option C: pair by hand (last resort)

Use this only if `connect` cannot work, for example on a computer where it cannot run. Android shows
**two different ports**. Read the next steps carefully.

1. Open **Developer options → Wireless debugging**, turn it on, tap the words, and tap **Pair device
   with pairing code**.
2. A dialog shows a **six-digit code** and an **IP address and port** inside the dialog. Leave it
   open: the code expires quickly and the pairing port closes with the dialog.
3. Run:

   ```bash
   adb mdns services
   adb pair <ip>:<pairing-port> <six-digit-code>
   adb connect <ip>:<connect-port>
   ```

`adb mdns services` lists `_adb-tls-pairing._tcp` (the **pairing** port, for `adb pair`) and
`_adb-tls-connect._tcp` (the **connection** port, for `adb connect`). The port on the main
**Wireless debugging** screen is the connection port, not the pairing port; using it with `adb pair`
gives `protocol fault (couldn't read status message)`.

- **`protocol fault`**: wrong port, or the dialog closed and the code expired. Reopen the pairing
  dialog and copy its address.
- **`failed to connect`**: the connection port changed or Wireless debugging is off. Copy the current
  IP:port from the main screen.
- **`Connection refused`**: turn Wireless debugging off and on, then reopen the pairing dialog.
- **No device found**: same Wi-Fi, no VPN, no guest network that isolates devices. Windows Firewall
  can block mDNS; type the address by hand.
- **The phone IP changed**: copy the new address; do not reuse the old one.
- **Android 10 or older**: there is no pairing dialog. Use USB.

On Windows, if USB shows nothing at all, also check **Device Manager** for **Android**, **ADB
Interface** or an unknown device with a yellow warning sign, and restart the server with
`adb kill-server` then `adb start-server`.

## Check the connection

```bash
adb devices -l
```

A good result looks like this (the serial and model will be different):

```text
<serial>    device product:<product> model:<model> device:<device> transport_id:1
```

Then run:

```bash
cleanyourphone doctor
cleanyourphone probe
```

From a checkout of this repository, use `python tools/phone.py doctor` and
`python tools/phone.py probe`.

`doctor` shows which ADB and which device the CLI will use. `probe` shows the model, Android version
and build.

If more than one device appears, `--serial` is a global option and goes **before** the command:
`cleanyourphone --serial <serial> doctor` (not `doctor --serial <serial>`). You can also set
`ANDROID_SERIAL=<serial>`.

It is normal for the same phone to appear twice during Wi-Fi debugging: once as an IP address and
once as an mDNS name. Pick one and use it for the whole session.

## Quick fixes

| What you see | What to do |
|---|---|
| `no devices` | Run `cleanyourphone connect --usb` (or `--qr`); it says what is missing. |
| `unauthorized` | Unlock the phone and accept **Allow USB debugging?**. If it never appears, revoke authorisations and replug. |
| `offline` | Another cable or port, then `adb kill-server` and `adb start-server`. |
| `more than one device` | `cleanyourphone --serial <serial> doctor`, or set `ANDROID_SERIAL`. |
| `protocol fault` on `adb pair` | You used the connection port. Use the port inside the pairing dialog. |
| `failed to connect` after pairing | Copy the current connection port from the main Wireless debugging screen. |
| mDNS finds nothing | Same Wi-Fi, VPN off, guest network off, or use `connect --code`. |
| Windows sees nothing | Data cable, direct port, File transfer mode, OEM driver. |

## Security

ADB can install apps, read logs and change settings. Treat it like a root password.

- Use your own computer and your own Wi-Fi.
- Turn **Wireless debugging** off when you finish.
- On a shared computer, revoke the phone's USB debugging authorisations.
- Never share your serial number, IMEI, IP address or pairing code in a public issue.

## Still stuck?

Open an issue at <https://github.com/jparedesDS/cleanyourphone/issues> with:

- the computer operating system;
- the phone model and Android version;
- the exact command you ran;
- the exact error message.

Remove serial numbers, IP addresses, pairing codes and account names before posting.
