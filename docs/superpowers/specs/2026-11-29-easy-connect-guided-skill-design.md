# Easy connect and a guided skill: design

Date: 2026-11-29

Status: draft for review

Scope: pieces 1 and 2 of the 2026-11 overhaul (see "Roadmap" at the end), plus the matching app
update. Pieces 3–6 get their own designs later.

## Intent and why

CleanYourPhone exists to help people keep an old or cheap Android phone usable: less bloat, less
battery drain, less slowness, for free and open source. People who most need it are often not
technical, and many keep an old phone because a new one is too expensive.

Today people get stuck **connecting the phone over ADB**. The skill asks them to find Developer
options, open Wireless debugging, tell a pairing port from a connection port, copy a six-digit code
before it expires, or understand data cables, MTP and drivers. The connection guide lives in a
separate document (`docs/CONNECT.md`). `SKILL.md` is 514 lines that an agent reads in one go, the
first response asks five questions at once, and the frontmatter `name` is not in the standard
lower-case form.

This design makes connecting something the tool does, not something the person has to understand,
and rewrites the skill as a short guided route a first-timer can follow.

The idea is inspired by cleanyour.tv (one prompt, the agent does the typing, the person answers a
few questions as they come up). That project still pairs manually; this one goes further with QR
pairing.

## Goals

1. A first-time user with no `adb` installed gets from "nothing" to `adb devices` showing `device`
   without ever typing or reading an IP address, a port or a pairing code, on Android 11+ over Wi-Fi.
2. On Android 8–10 (old phones), USB is the guided main path, and every USB failure ends in one plain
   next step (cable, USB mode, prompt, driver, permissions), not a raw adb error.
3. The person always sees what they need to see (the QR code and the steps), even when the agent's
   shell output is hidden from them.
4. `SKILL.md` becomes a short guided route: numbered steps ("Paso 2 de 7"), one question at a time,
   plain-language lines the agent can say, and a clear success check per step. Detail moves to
   reference files the agent opens only when needed.
5. The skill works for a person who only pasted `SKILL.md` or `PROMPT.md`, not only for a cloned repo.
6. The Windows app gains QR pairing and the plain-language USB diagnostics from the same CLI code.
7. No safety rule is weakened.

## Non-goals (later pieces)

- Android 5–7 support (piece 3).
- A cross-device package catalog and a plan for phones without a profile (piece 3).
- The community results bench (piece 4) and active profile research/promotion (piece 5).
- Speed and battery tune-ups beyond what the skill already does (piece 6).
- A macOS or Linux app. `adb tcpip 5555` for Android 8–10 over Wi-Fi.
- Translating the CLI's terminal output. The CLI stays English; the agent and the app translate.

## Anti-goals

- The main path still asks the person to read or copy an IP, a port or a code.
- A wall of text: the skill dumping all questions, all commands or all package names at once.
- The CLI making network calls, opening a listening socket, or downloading anything. It only talks
  to the local `adb` and the local USB/device stack.
- Storing, logging or printing the pairing password anywhere except inside the QR shown to the
  person.
- A connection flow that "succeeds" without `adb devices` showing the phone as `device`.
- Copying the protected-package list into `SKILL.md` again; `tools/protected.py` stays the only source.

## Constraints

- `tools/` stays stdlib-only Python 3.10+, cross-platform (Windows, macOS, Linux), tested without a
  phone or a real `adb`, using the fake transport pattern from `tests/test_simulation.py`.
- Every command that needs a device fails with a clear message and exit code 2 without one.
- `python tools/phone.py …` keeps working; `cleanyourphone`/`cyp` from PyPI is the same CLI.
- `SKILL.md` stays at the repository root (the website, the app, `PROMPT.md` and READMEs link to it).
- Wireless debugging and QR pairing need Android 11+ and Platform-Tools 31.0.0+ (`adb mdns`).
- The app keeps its invariants: it never calls `adb` for package changes; the CLI performs every
  write. Connecting is not a package change; the app already pairs over Wi-Fi itself.

## Approaches considered

- **A. A new `connect` command that does the work (chosen).** The CLI checks `adb`, generates the QR,
  shows it on a local page in the browser, waits for the phone to scan it, pairs and connects; over
  USB it diagnoses failures in plain language. `--json` lets the app reuse it. The skill only runs
  `connect` and relays its messages. Most code, but the only option where connecting depends on
  neither the person nor the agent, and the app inherits it.
- **B. Skill text only.** The agent installs a QR library with `pip` and improvises the flow each
  time. Fast to write, but every agent does it differently, fails differently, and the app gains
  nothing.
- **C. CLI primitives only.** The CLI emits the QR payload, waits and diagnoses, but shows nothing;
  the app and the skill each draw their own screen. Two interfaces to maintain, and the agent still
  has to render the QR for the person.

The maintainer chose **A**.

## Design

### 1. `cleanyourphone connect`

One command, one job: end with exactly one phone in state `device`, or a plain-language reason and
next step.

```text
cleanyourphone connect            # auto: reuse a connected phone, else ask Wi-Fi QR or USB
cleanyourphone connect --qr       # Wi-Fi QR pairing (Android 11+)
cleanyourphone connect --usb      # wait for and diagnose a USB connection
cleanyourphone connect --code     # Wi-Fi pairing-code fallback (prompts for the six digits)
cleanyourphone connect --no-browser   # do not open the page; print the page path instead
cleanyourphone connect --lang es  # language of the local page (default from the OS locale; en/es)
cleanyourphone connect --timeout 180  # seconds to wait for a scan or a USB device (default 180)
```

Flow:

1. **ADB present and recent.** If `adb` is missing, or older than 31.0.0 for Wi-Fi, stop with code
   `adb_missing` / `adb_too_old`, exit 2, and print the exact install command for this OS. The CLI
   never installs anything itself; the skill tells the agent to run that command with the person's
   consent:
   - Windows: `winget install --id Google.PlatformTools -e --accept-source-agreements --accept-package-agreements`
   - macOS: `brew install --cask android-platform-tools`
   - Linux: the distro package if it is 31.0.0+, else Google's official Platform-Tools zip.
   The builder verifies each command and package version before release (see "Left to the builder").
2. **Already connected.** If exactly one device is in state `device`, report `connected` and exit 0.
   If more than one, report `multiple_devices` with model + transport labels (never raw serials in
   the human text) and exit 2; the user picks one with `--serial`.
3. **Wi-Fi QR (Android 11+).**
   - Generate a random service name `cyp-<8 random alphanumerics>` and a random password of
     10 alphanumerics with `secrets`.
   - Build the payload `WIFI:T:ADB;S:<name>;P:<password>;;` (the format Android Studio uses for
     "Pair device with QR code").
   - Render it as a QR code (see §2) into a self-contained local HTML file in a fresh temp
     directory, with the phone steps next to it (see §3), and open it with `webbrowser`.
   - Poll `adb mdns services` (every 1–2 s) for an `_adb-tls-pairing._tcp` entry whose instance name
     equals `<name>`, then run `adb pair <host>:<port> <password>`.
   - After pairing, poll for an `_adb-tls-connect._tcp` entry on the same host and run
     `adb connect <host>:<port>` unless adb has already auto-connected; finish when that device is
     `device`.
   - Delete the HTML file (it contains the password) when the command ends, on success, failure,
     timeout or Ctrl-C.
   - Before polling, run `adb mdns check`; if mDNS is unavailable report `mdns_unavailable` with the
     fix (same Wi-Fi, no VPN/guest network, allow adb through the firewall) and offer `--code`/`--usb`.
4. **USB.** Poll `adb devices -l` and translate the state:
   - `device` → `connected`.
   - `unauthorized` → `usb_unauthorized`: "Unlock the phone and tap Allow on *Allow USB debugging?*;
     tick *Always allow*."
   - `offline` → `usb_offline`: another cable/port, then restart the adb server (the CLI may do
     `adb kill-server`/`start-server` once itself).
   - `no permissions` (Linux) → `usb_no_permission`: udev rules / `plugdev` with the exact command.
   - Nothing listed → ask the OS what it sees (local, read-only):
     - Windows: PowerShell `Get-PnpDevice -PresentOnly` filtered to the USB/WPD/Android classes.
       Phone seen as a portable device (MTP/PTP) but no ADB interface → `usb_debugging_off`. ADB
       interface with a driver error → `usb_driver_missing` (official OEM driver; Google USB Driver
       for Pixel). Nothing new at all → `usb_not_seen` (data cable, direct port, unlock, USB mode).
     - macOS: `system_profiler SPUSBDataType`; Linux: `/sys/bus/usb/devices` or `lsusb`. Same codes
       where they can be told apart; otherwise `usb_not_seen`.
5. **Code fallback (`--code`).** The existing pairing-code flow, guided: mDNS discovery of the
   pairing and connect services, a prompt for the six digits (never echoed or logged), pair,
   connect. Manual IP:port only as the last resort, with the "two ports" explanation.
6. **Timeout/Ctrl-C** → `timeout` / `interrupted`, with what was not changed (nothing on the phone
   ever changes in `connect`) and the next step.

Output:

- Human mode: short lines, one step at a time, each failure ending in "Next:".
- `--json`: newline-delimited JSON events on stdout, one per state change:
  `{"event": "<code>", "message": "<English text>", "next": "<English next step>", ...}`.
  The `qr` event carries `payload` and `modules` (the QR matrix as rows of 0/1) so the app can draw
  it without a QR library; `connected` carries `serial`, `transport`, `model`. Stable codes are the
  contract; the text is for humans.
- Exit codes: 0 connected, 2 needs the person (any failure or timeout), 130 interrupted.
- The pairing password and code never appear in human output, logs or JSON other than the `qr`
  event's `payload`/`modules`.

`doctor`'s "no devices" hint points to `connect` instead of the current USB-only lines.

### 2. QR encoder

A QR encoder is easy to get subtly wrong and hard to verify without a decoder, so the CLI vendors
Project Nayuki's **QR Code generator** (Python, MIT licence, single module) under
`tools/_vendor/qrcodegen.py` with its licence header, listed in a `THIRD_PARTY_NOTICES.md`. It is
pure Python and stdlib-only, so it does not add an install-time dependency. `CLAUDE.md`/`AGENTS.md`
gain one line: vendored, licence-compatible, pure-Python code is allowed in `tools/_vendor/`; nothing
is downloaded or installed at runtime.

Use error correction level M, byte mode; the payload fits in a small version. Render as inline SVG
(crisp at any zoom, works in light and dark themes with a white quiet zone of 4 modules).

### 3. The local page

A single self-contained HTML file (inline CSS and SVG, no scripts from the network, no fonts from the
network) in English or Spanish:

- Title: "Scan this with your phone".
- The QR, large.
- The phone steps for Android 11+, numbered, with brand notes where the path differs (Samsung,
  Xiaomi/Redmi/POCO, OnePlus/OPPO/realme, Motorola, Pixel):
  1. Turn on Developer options (Build number ×7; brand-specific location).
  2. Developer options → **Wireless debugging** → on (same Wi-Fi as this computer).
  3. Tap the words **Wireless debugging** → **Pair device with QR code** → scan.
- "When your phone says it is paired, go back to the chat/app." The page is static; the CLI and the
  agent report progress.
- A short "Can't use Wi-Fi? Use a cable" box with the USB steps.

The same step texts (en/es) live in one Python module so the page, `--code` prompts and the skill's
reference file do not drift.

### 4. The skill

`SKILL.md` becomes a guided route of about 200 lines:

- Frontmatter: `name: cleanyourphone`; `description` starts with "Use when" and lists only
  triggering situations (debloat, slow phone, battery drain, ads, old Android phone), not the
  procedure.
- **How to talk to the person**: their language; one question per message; plain words (say
  "cable" and "the phone's settings", not "transport" or "IME"); before each step say what will
  happen and how long it takes; after each step say what changed. Show progress as "Paso N de 7" /
  "Step N of 7".
- **Rules**: the existing non-negotiables, shortened, same substance (disable never uninstall,
  back up first, protected list via `cleanyourphone protected`, role checks, ask before anything
  they use, ≤5 per batch + verify, reboot + verify, close ADB, stop conditions).
- **The route** (each step: what to say, what to run, what success looks like, where to look if it
  fails):
  1. **Prepare**: ask only the phone model first; get the CLI ready (§5); get `adb` ready (`connect`
     tells you).
  2. **Connect**: ask whether the phone has Android 11+ (with where to look: Settings → About phone →
     Android version) or say "if you are not sure, we'll try the cable"; run `connect`; relay each
     message.
  3. **Check**: `doctor`, `probe`; stop conditions explained in plain words.
  4. **Back up**: `backup`, `bench snapshot --label before`; tell them where it is.
  5. **Choose**: ask the remaining questions one at a time, only those that matter for the packages
     in this phone's plan (banking, WhatsApp, smartwatch, …); show the plan as a short table; get
     approval.
  6. **Apply**: batches of ≤5 with `disable`, verify after each; what to do if it breaks.
  7. **Finish**: reboot, verify, the person's own checks (call, SMS, camera…), report, `bench`
     compare, close ADB, undo command.
- **Reference files** in `references/`, opened only when needed:
  `connect.md` (manual fallbacks, brand paths, error table), `triage.md` (good candidates, ask,
  never, manual classification of unknown packages), `recovery.md` (restore, safe mode, boot loop),
  `dns.md` (Private DNS phase), `manual-adb.md` (raw `adb` equivalents when the CLI cannot be used),
  `feedback.md` (optional feedback/profile request).
- If a reference file is not on disk (the person pasted only `SKILL.md`), the agent reads it from
  `https://raw.githubusercontent.com/jparedesDS/cleanyourphone/main/references/<file>`.
- `docs/` stays the human documentation. `docs/CONNECT.md` is rewritten around `connect` (QR first,
  USB second, manual last) and keeps its URL because the app links to it. Agent-facing detail lives
  in `references/` only; `docs/` pages link there instead of repeating it.

### 5. Getting the CLI and the skill

- The skill's primary command form becomes `cleanyourphone …`. If it is missing, the agent installs
  it from PyPI (`python -m pip install --user cleanyourphone`, or `pipx`/`uvx` when present) with the
  person's consent; if Python itself is missing on Windows, `winget install Python.Python.3.12`. In a
  cloned repo, `python tools/phone.py …` is the same CLI.
- `PROMPT.md`/`PROMPT.es.md` shrink to: the model, "read SKILL.md and follow it", and the
  non-negotiables. Their "before you start" USB block is replaced by "your agent will guide you".
- README "Quick start" gains one-line skill install options for common agents, each verified against
  that agent's current docs before it is published (see "Left to the builder").

### 6. App update (cleanyourphone-app)

- Pin the sidecar to the new CLI tag.
- Connect page: **QR** becomes the first Wi-Fi option. The app runs the sidecar
  `connect --qr --json --no-browser`, reads its NDJSON events while it runs, draws the `modules`
  matrix as the QR in the window, and shows the same phone steps (its own en/es i18n keyed by event
  code). The existing pairing-code tab stays as the fallback. USB uses `connect --usb --json` and
  maps the USB codes to i18n messages.
- `services/cli.py` gains a streaming call (line-by-line reading with cancel) for `connect`; other
  commands keep the current run-to-completion call.
- The QR password is held only by the sidecar process and the drawn matrix; the app never logs the
  `qr` event.
- Bump the app version (minor) and update the README screenshots for the connect page.

### 7. Running `connect` from an agent or the app

Agent shells usually have no terminal, often time out around 120 s and may show output only when
the process exits. So:

- **No prompts on the agent path.** The skill has the agent ask the person itself and always pass
  `--qr` or `--usb`. Auto mode only prompts when stdin is a terminal; otherwise it reuses a connected
  phone or exits 2 with `choose_method`.
- **Fits under a shell timeout.** The default `--timeout` is 90 s. The skill first walks the person
  to the *Pair device with QR code* screen, then runs `connect --qr`, so the scan happens inside that
  window. On `timeout` the agent simply runs it again; every run makes a new QR and password.
- **Human output is flushed line by line**, but the agent tells the person what to do *before*
  running the command, so nothing depends on seeing output live.
- **`--code` digits** come from stdin: `getpass` when stdin is a terminal, otherwise one line read
  from the pipe (e.g. the agent pipes the six digits the person typed in chat). Never from argv.
  The app keeps its own pairing-code path in `services/adb_wifi.py`; only QR and USB move to the CLI.
- **No HTML file in `--json` mode.** The page (which holds the password) is written only when a
  browser page is used. With `--json` (the app) the QR exists only in the event stream and the
  sidecar's memory, so killing the process to cancel leaves nothing behind. `--no-browser` without
  `--json` writes the page and prints its path, and deletes it on exit as usual.
- **`multiple_devices`** lists a numbered line per phone: model, transport and serial. `--serial`
  takes the serial; the skill tells the agent to ask the person by model, not by serial.

## Testing and verification

- Unit tests (stdlib `unittest`, fake transport):
  - `adb mdns services` parsing, including the instance-name match and multiple phones.
  - The `connect` state machine for every code above, timeouts and Ctrl-C cleanup (the HTML file is
    deleted).
  - The QR payload format, password/name randomness and alphabet, and that the secret never reaches
    human output or non-`qr` JSON.
  - The vendored encoder against a few of its upstream test vectors, and the SVG renderer.
  - USB OS-diagnosis parsing from captured `Get-PnpDevice`, `system_profiler` and `/sys` samples.
  - `tests/test_docs.py`: `SKILL.md` frontmatter shape and length budget, every `references/` link
    exists, no copy of the protected list in `SKILL.md`.
- Real-device release gate (cannot be faked), run by the maintainer on Windows with a current
  Platform-Tools and their own phones (Android 11 and Android 16):
  (a) QR pairing on both phones, (b) a quick USB check on one phone of the new plain-language
  messages (`unauthorized`, "USB debugging off"); the USB connection itself already works and is not
  changed, only its failure messages, (c) one first-timer run of the new skill with an agent, noting where
  they hesitated. Record the model, Android version and agent in the PR. No Android 8–10 phone is
  available: the USB path is the same code on every version, but the release notes say it was not
  tested on Android 8–10 and invite reports.
- Release order: all work on branches, PRs open, then **stop until the maintainer's device test
  passes**. Only after their go-ahead: tag the CLI `v0.4.0`, publish to PyPI, then pin the app's
  sidecar to that tag and finish the app PR.
- App: its existing CI plus tests for the event parser, the QR drawing from a known matrix and the
  i18n keys for every event code.

## Calls made in this design (for review)

- The QR payload/flow follows Android Studio's "Pair device with QR code" behaviour.
- The QR encoder is vendored (Nayuki, MIT) instead of hand-written; `tools/` rules gain a
  `_vendor/` exception for pure-Python, licence-compatible code.
- The CLI prints install commands for `adb` but never downloads; the agent runs them with consent.
- The local page is a static file, not a local server, and is deleted when `connect` ends.
- The page and the app are en/es only in this piece; other languages later.
- The skill switches its primary form to `cleanyourphone …` and keeps `SKILL.md` at the root.
- The app reuses the CLI's `connect` for QR and USB instead of reimplementing them.
- Versions: CLI minor bump (0.4.0), app minor bump.

## Left to the builder

- The exact poll intervals, default timeout and the `adb` version parser.
- Verifying the install commands (winget id, brew cask, Linux package versions) and the one-line
  skill install options for each agent against current docs; drop any that cannot be verified.
- The exact `Get-PnpDevice` classes/filters, checked against at least one real Windows machine.
- How the brand notes are worded, within the en/es step module.
- The split of `SKILL.md` content into the reference files, within the 200-line budget.
- The commit sequence and PR split (CLI, skill/docs, app).

## Roadmap (agreed order)

1. Easy connect (this design).
2. Guided skill (this design).
3. Any phone without blocking: cross-device package catalog seeded from the 158 profiles; plan for
   unknown phones that only proposes known packages; Android 5–7.
4. Community results bench: opt-in, previewed, redacted results into GitHub, aggregated per package.
5. Active profile research: tooling to add many more models from public firmware dumps and promote
   them to `device` with bench evidence.
6. Speed and battery: reversible tune-ups for slow phones (animations, background limits, finding
   battery drain, app optimisation).
7. The app is updated at the end of every piece.
