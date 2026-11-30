# Easy connect and a guided skill: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `cleanyourphone connect` gets a first-timer from "no adb" to a connected phone by QR (Android 11+) or a diagnosed USB cable, the skill becomes a short guided 7-step route, and the Windows app reuses `connect` for QR and USB.

**Architecture:** New stdlib modules in `tools/` (`qr.py`, `connect_text.py`, `connect.py`) plus a vendored pure-Python QR encoder; `phone.py` wires the `connect` subcommand. `SKILL.md` is rewritten around `connect` with detail in `references/`. The app streams `connect --json` NDJSON events from the sidecar and draws the QR from the `modules` matrix.

**Tech Stack:** Python 3.10+ stdlib, `unittest` (CLI repo); Python 3.12, PySide6, pytest + pytest-qt (app repo).

**Spec:** `docs/superpowers/specs/2026-11-29-easy-connect-guided-skill-design.md`

## Global Constraints

- `tools/` is stdlib-only; the only exception is vendored pure-Python, licence-compatible code in `tools/_vendor/`. Nothing is downloaded or installed at runtime.
- `connect` never changes the phone, never makes a network call of its own, never opens a listening socket.
- The pairing password/code never appears in human output, logs, or any JSON event other than `qr` (`payload`, `modules`).
- QR payload exactly `WIFI:T:ADB;S:<name>;P:<password>;;`; name `cyp-` + 8 chars of `[A-Za-z0-9]`; password 10 chars of `[A-Za-z0-9]`, both from `secrets`.
- Minimum Platform-Tools for Wi-Fi: `31.0.0`.
- `connect --timeout` default `90` seconds. Exit codes: `0` connected, `2` needs the person, `130` interrupted.
- Page languages `en` and `es` only; CLI terminal text stays English.
- `python tools/phone.py …` and the installed `cleanyourphone`/`cyp` must both work.
- Suite passes on Windows, macOS, Linux: `python -m unittest discover -s tests -v`.
- CLI version becomes `0.4.0`; app version becomes `0.3.0`.
- Commit titles `area: what changed`; every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Nothing is pushed, tagged or published until the maintainer's device test passes (Task 11 is gated).

## Event codes (contract shared by CLI, skill and app)

`adb_missing`, `adb_too_old`, `multiple_devices`, `choose_method`, `connected`, `qr`, `waiting_scan`, `paired`, `mdns_unavailable`, `pair_failed`, `connect_failed`, `usb_waiting`, `usb_unauthorized`, `usb_offline`, `usb_no_permission`, `usb_debugging_off`, `usb_driver_missing`, `usb_not_seen`, `code_waiting`, `code_invalid`, `timeout`, `interrupted`.

Every event JSON line: `{"event": <code>, "message": <English>, "next": <English or "">}` plus: `qr` → `payload`, `modules`, `page` (path or null); `connected` → `serial`, `transport` (`usb`|`wifi`), `model`; `multiple_devices` → `devices: [{serial, model, transport}]`; `adb_missing`/`adb_too_old` → `install` (command string).

## Review Focus

1. A phone already connected over Wi-Fi is listed twice by `adb devices` (IP:port and `adb-…._adb-tls-connect._tcp`): it must count as one phone, not `multiple_devices`.
2. Another pairing service is advertised on the network (a second phone, or a QR from another computer): only the exact instance name from this run may be paired.
3. The browser cannot be opened (`webbrowser.open` returns False, SSH, headless): the person still needs the page, so the output says where the file is.
4. `adb mdns check`/`adb mdns services` time out or fail on the first call (adb server starting, Windows Firewall prompt): report `mdns_unavailable` with the fix, never a traceback.
5. Ctrl-C or an exception during polling: the page file holding the password is deleted, and the exit code is 130 for Ctrl-C.

---

## Part A: CLI and skill (repo `cleanyourphone`, branch `feat/easy-connect-guided-skill`)

### Task 1: Vendored QR encoder and `tools/qr.py`

**Files:**
- Create: `tools/_vendor/__init__.py` (empty), `tools/_vendor/qrcodegen.py`, `THIRD_PARTY_NOTICES.md`, `tools/qr.py`
- Modify: `pyproject.toml` (`packages = ["cleanyourphone", "cleanyourphone._vendor"]`), `MANIFEST.in` if it filters `tools/`, `AGENTS.md` and `CLAUDE.md` (one line under code rules: "Vendored pure-Python, licence-compatible code may live in `tools/_vendor/` with its licence header and an entry in `THIRD_PARTY_NOTICES.md`; nothing is downloaded or installed at runtime.")
- Test: `tests/test_qr.py`

**Interfaces:**
- Produces:
  - `new_pairing_secret() -> tuple[str, str]` → `(name, password)`
  - `adb_pairing_payload(name: str, password: str) -> str`
  - `qr_modules(text: str) -> list[list[int]]` (rows of 0/1, no quiet zone, ECC MEDIUM)
  - `qr_svg(modules: list[list[int]], scale: int = 8, border: int = 4) -> str`

- [ ] **Step 1: Vendor the encoder.** Copy `python/qrcodegen.py` from `nayuki/QR-Code-generator` tag `v1.8.0` unchanged into `tools/_vendor/qrcodegen.py`; keep its MIT header; add the project name, URL, tag and the full MIT text to `THIRD_PARTY_NOTICES.md`.
- [ ] **Step 2: Write the failing tests** in `tests/test_qr.py` (import like the other tests: `sys.path.insert(0, ROOT / "tools")`, `import qr`):
  - `test_secret_shape`: 50 calls; every name matches `^cyp-[A-Za-z0-9]{8}$`, every password `^[A-Za-z0-9]{10}$`; all 50 names distinct.
  - `test_payload_format`: `adb_pairing_payload("cyp-abcd1234", "Pw12345678") == "WIFI:T:ADB;S:cyp-abcd1234;P:Pw12345678;;"`; `ValueError` when name or password contains any of `;:\,"` or is empty.
  - `test_modules_structure`: for the payload above, matrix is square, `size == 4*v+17` for some `v` in 1..10, only 0/1, and the three 7×7 finder patterns are present (top-left, top-right, bottom-left: outer ring 1, ring 0, 3×3 core 1).
  - `test_modules_deterministic`: same text → identical matrix.
  - `test_svg`: output starts with `<svg`, contains `viewBox="0 0 {size+8} {size+8}"` for border 4, has a white background rect, and one dark path/rect group; contains no `<script`.
- [ ] **Step 3: Run** `python -m unittest tests.test_qr -v` → FAIL (`No module named 'qr'`).
- [ ] **Step 4: Implement `tools/qr.py`.** Import the encoder with the repo's dual pattern (`from ._vendor import qrcodegen` / fallback `from _vendor import qrcodegen`). `qr_modules` uses `QrCode.encode_text(text, QrCode.Ecc.MEDIUM)` and `get_module(x, y)`. `qr_svg` draws one `<path>` of unit squares in a `viewBox`, width/height = `(size+2*border)*scale`, `shape-rendering="crispEdges"`, black on white regardless of theme.
- [ ] **Step 5: Run** `python -m unittest tests.test_qr -v` → PASS. Then `python -m pip install -e . && python -c "import cleanyourphone.qr"` → no error.
- [ ] **Step 6: Optional decoder check (dev only, not a test).** If `opencv-python` can be installed in a throwaway venv, decode the SVG rendered to PNG and confirm it returns the payload; otherwise note in the PR that the device test covers it.
- [ ] **Step 7: Commit** `tools: add a vendored QR encoder for ADB pairing`.

### Task 2: Step and message texts (`tools/connect_text.py`)

**Files:**
- Create: `tools/connect_text.py`
- Test: `tests/test_connect_text.py`

**Interfaces:**
- Produces:
  - `MESSAGES: dict[str, tuple[str, str]]` → event code → `(message, next)` in English, one entry for every code in "Event codes".
  - `PAGE_TEXT: dict[str, dict[str, str]]` → `"en"`/`"es"` → keys `title`, `intro`, `step_dev_options`, `step_wireless`, `step_scan`, `after_scan`, `usb_title`, `usb_steps`, `brand_title`.
  - `BRAND_NOTES: dict[str, dict[str, str]]` → lang → brand key (`samsung`, `xiaomi`, `oneplus_oppo_realme`, `motorola`, `pixel`) → where Build number / Developer options are.
  - `pick_lang(explicit: str | None) -> str` → `explicit` if in (`en`,`es`), else `es` when `locale.getlocale()[0]` (or `LANG`) starts with `es`, else `en`.
  - `install_hint(system: str) -> str` → `Windows`: `winget install --id Google.PlatformTools -e --accept-source-agreements --accept-package-agreements`; `Darwin`: `brew install --cask android-platform-tools`; else `sudo apt install adb (if it is 31.0.0 or newer), otherwise download Platform-Tools from https://developer.android.com/tools/releases/platform-tools`.

- [ ] **Step 1: Write the failing tests:**
  - `test_every_code_has_text`: the set of `MESSAGES` keys equals the event-code list in this plan (copy it into the test as a literal); every message non-empty, ASCII-only (Windows consoles).
  - `test_page_text_parity`: `PAGE_TEXT["en"].keys() == PAGE_TEXT["es"].keys()`, same for `BRAND_NOTES`; no value empty.
  - `test_no_ports_on_main_path`: none of `step_*` texts contains `IP`, `port`, `puerto`.
  - `test_pick_lang`: `pick_lang("es") == "es"`, `pick_lang("fr")` falls back by locale (patch `locale.getlocale` to `("es_ES", "UTF-8")` → `"es"`, `("de_DE", …)` → `"en"`).
  - `test_install_hint`: exact strings above for `Windows` and `Darwin`; Linux hint mentions `31.0.0`.
- [ ] **Step 2: Run** `python -m unittest tests.test_connect_text -v` → FAIL.
- [ ] **Step 3: Implement** the module. Copy for steps: QR path from the spec §3 (Developer options → Wireless debugging on, same Wi-Fi → tap the words "Wireless debugging" → "Pair device with QR code" → scan). Spanish uses the Android Spanish menu names ("Opciones para desarrolladores", "Depuración inalámbrica", "Vincular dispositivo con código QR"). Verify the winget id with `winget show --id Google.PlatformTools -e` and the cask with brew's formula page; if either cannot be verified, keep the official download URL as the hint for that OS.
- [ ] **Step 4: Run** the tests → PASS.
- [ ] **Step 5: Commit** `tools: add plain-language connect steps and messages`.

### Task 3: Pure connect helpers (`tools/connect.py`, part 1)

**Files:**
- Create: `tools/connect.py`
- Test: `tests/test_connect.py` (class `HelpersTest`)

**Interfaces:**
- Consumes: `adb.devices()` row shape `{"serial", "state", "details"}`.
- Produces:
  - `MIN_WIFI_ADB = (31, 0, 0)`
  - `parse_adb_version(text: str) -> tuple[int, int, int] | None` from the `Version X.Y.Z-…` line of `adb version`.
  - `@dataclass(frozen=True) MdnsEntry(name: str, service: str, host: str, port: int)`; `service` normalised without trailing dot.
  - `parse_mdns(text: str) -> list[MdnsEntry]`
  - `usb_code(row: dict) -> str` → `connected` | `usb_unauthorized` | `usb_offline` | `usb_no_permission`
  - `online_phones(rows: list[dict]) -> list[dict]` → rows in state `device`, with an IP:port row and an `adb-<id>…._adb-tls-connect._tcp` row for the same `model:` in `details` collapsed into one.
  - `phone_label(row: dict) -> dict` → `{"serial", "model", "transport"}`; transport `wifi` when the serial contains `:` or `._adb-tls-connect`, else `usb`.
  - `ANDROID_VENDOR_IDS: frozenset[str]` (lower-case hex: `18d1` Google, `04e8` Samsung, `2717` Xiaomi, `2a70` OnePlus, `22b8` Motorola, `22d9` OPPO/realme, `12d1` Huawei, `0fce` Sony, `1004` LG, `0bb4` HTC, `2d95` vivo, `29a9` Nothing)
  - `diagnose_windows(pnp_json: str) -> str`, `diagnose_macos(profiler_text: str) -> str`, `diagnose_linux(vendor_ids: list[str]) -> str` → `usb_driver_missing` | `usb_debugging_off` | `usb_not_seen`

- [ ] **Step 1: Write the failing tests:**
  - `test_parse_adb_version`: `"Android Debug Bridge version 1.0.41\nVersion 35.0.2-12147458\nInstalled as C:\\x\\adb.exe\n"` → `(35, 0, 2)`; `"Version 30.0.5-6877874"` → `(30, 0, 5)`; garbage → `None`.
  - `test_parse_mdns`: input `"List of discovered mdns services\ncyp-abcd1234\t_adb-tls-pairing._tcp.\t192.168.1.42:37123\nadb-XYZ-1a2b3c\t_adb-tls-connect._tcp\t192.168.1.42:37099\n"` → two entries with exact fields; lines separated by runs of spaces also parse; IPv6 host `[fe80::1]:5555` keeps host `fe80::1`; malformed lines skipped.
  - `test_usb_code`: states `device`, `unauthorized`, `offline` map as above; row `{"serial": "X", "state": "no", "details": "permissions (user in plugdev group; are your udev rules wrong?)…"}` → `usb_no_permission`.
  - `test_online_phones_dedupes_wifi_twin` (Review Focus 1): rows `192.168.1.42:37099 device … model:Pixel_8` and `adb-XYZ-1a2b3c._adb-tls-connect._tcp device … model:Pixel_8` → one phone; a USB row with another model → two phones.
  - `test_diagnose_windows`: captured JSON samples (inline strings) — an entry `{"Class": "AndroidUsbDeviceClass", "FriendlyName": "ADB Interface", "ConfigManagerErrorCode": 28}` → `usb_driver_missing`; only `{"Class": "WPD", "FriendlyName": "Pixel 8", "ConfigManagerErrorCode": 0}` → `usb_debugging_off`; `[]`, `""` and invalid JSON → `usb_not_seen`; a single object (not a list, as `ConvertTo-Json` emits for one item) is accepted.
  - `test_diagnose_macos`: text containing `Vendor ID: 0x18d1  (Google Inc.)` → `usb_debugging_off`; no Android vendor → `usb_not_seen`.
  - `test_diagnose_linux`: `["1d6b", "2717"]` → `usb_debugging_off`; `["1d6b"]` → `usb_not_seen`.
- [ ] **Step 2: Run** `python -m unittest tests.test_connect -v` → FAIL.
- [ ] **Step 3: Implement** the helpers. Windows diagnosis: an ADB-class or `ADB Interface` entry with error code ≠ 0 → driver missing; an ADB entry with code 0 but adb sees nothing is `usb_not_seen` (adb server issue, handled by the flow's one restart); a `WPD` entry whose name is not a known non-phone → debugging off.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `tools: parse adb mdns, USB states and OS USB listings`.

### Task 4: The connect flow, local page and `connect` command

**Files:**
- Modify: `tools/connect.py`, `tools/phone.py` (`VERSION = "0.4.0"`, `connect` subparser, `cmd_connect`, `cmd_doctor` "no devices" hint → `Run: cleanyourphone connect`)
- Test: `tests/test_connect.py` (classes `FlowTest`, `CommandTest`)

**Interfaces:**
- Consumes: Task 1 (`new_pairing_secret`, `adb_pairing_payload`, `qr_modules`, `qr_svg`), Task 2 (`MESSAGES`, `PAGE_TEXT`, `BRAND_NOTES`, `pick_lang`, `install_hint`), Task 3 helpers, `adb.adb_run`, `adb.devices`, `adb.ADB`.
- Produces:
  - `class Reporter(json_mode: bool, stream: TextIO = sys.stdout)` with `emit(code: str, **fields) -> None` (human: `message`, then `Next: <next>` when non-empty, flushed; JSON: one line, flushed).
  - `render_page(svg: str, lang: str) -> str`; `write_page(svg: str, lang: str) -> Path` (fresh `tempfile.mkdtemp(prefix="cyp-connect-")`, file `connect.html`, UTF-8).
  - `run_connect(method: str, *, reporter: Reporter, lang: str, timeout: float = 90, open_browser: bool = True, write_file: bool = True, serial: str | None = None, interactive: bool | None = None, stdin: TextIO = sys.stdin, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep, system: str = platform.system(), browser: Callable[[str], bool] = webbrowser.open) -> int`; `method` in `auto`, `qr`, `usb`, `code`.
  - CLI: `connect [--qr | --usb | --code] [--no-browser] [--lang {en,es}] [--timeout SECONDS] [--json]` (mutually exclusive group; `--json` also accepted after the subcommand like `dns`/`bench`).

Flow rules (from spec §1 and §7):
- adb missing → `adb_missing` (+`install`) exit 2. Version < 31.0.0 → `adb_too_old` exit 2 for `qr`/`code`; `usb` continues.
- Already one phone online (`online_phones`) → `connected` exit 0 for any method. More than one → `multiple_devices` exit 2, unless `serial` matches one.
- `auto`: if `interactive` (default `stdin.isatty()`) ask "Wi-Fi QR (Android 11+) or cable? [q/u]"; otherwise emit `choose_method` exit 2.
- `qr`: `adb mdns check` → on failure/`AdbError` `mdns_unavailable` exit 2. Emit `qr` (page path when written, `null` with `--json`), open browser when allowed; if `browser(url)` returns False, the human `qr` line says "Open this file in your browser: <path>". Poll `adb mdns services` every 1.5 s; pair only an `_adb-tls-pairing._tcp` entry whose `name` equals this run's name (`adb pair host:port password`, output must contain `Successfully paired`, else `pair_failed`). Emit `paired`, then poll for `online_phones` or an `_adb-tls-connect._tcp` entry on the same host (then `adb connect host:port`); success → `connected`; deadline → `connect_failed`.
- `usb`: poll `adb devices -l` every 1.5 s; translate with `usb_code`; emit each new state once; with no rows past 6 s run the OS diagnosis once (`powershell -NoProfile -Command "Get-PnpDevice -PresentOnly | Where-Object { $_.Class -in 'WPD','AndroidUsbDeviceClass','USB' } | Select-Object Class,FriendlyName,ConfigManagerErrorCode | ConvertTo-Json"`, `system_profiler SPUSBDataType`, or `/sys/bus/usb/devices/*/idVendor`) and emit its code; on `usb_offline` run `adb kill-server` + `adb start-server` once.
- `code`: discover pairing + connect services; read six digits with `getpass.getpass` when interactive, else one line from `stdin`; non-six-digit → `code_invalid` exit 2; then pair/connect as in `qr`.
- Deadline reached → `timeout` exit 2. `KeyboardInterrupt` → `interrupted` exit 130. A `finally` deletes the page file and its directory in every case.

- [ ] **Step 1: Write the failing tests** with a scripted fake: patch `adb.adb_run` with a `FakeAdb` whose `__call__(args, serial=None, timeout=120)` returns `subprocess.CompletedProcess` from a queue per command (`version`, `devices -l`, `mdns check`, `mdns services`, `pair …`, `connect …`), and pass fake `clock`/`sleep`/`browser`:
  - `test_adb_missing` (patch `adb.ADB = None`): exit 2, one JSON event `adb_missing` with `install` for `system="Windows"` equal to the Task 2 hint.
  - `test_adb_too_old_blocks_qr_not_usb`.
  - `test_already_connected_any_method`: exit 0, `connected` with `transport` and `model`.
  - `test_wifi_twin_is_one_phone` (Review Focus 1, through `run_connect`).
  - `test_multiple_devices`: exit 2; event lists both `{serial, model, transport}`.
  - `test_auto_non_interactive_asks_method`: `choose_method`, exit 2, nothing read from stdin.
  - `test_qr_happy_path`: services first empty, then the pairing entry with this run's name → `adb pair` called with that host:port and the password embedded in the emitted `payload`; then connect entry → `adb connect`; events in order `qr`, `waiting_scan`, `paired`, `connected`; exit 0.
  - `test_qr_ignores_foreign_pairing_service` (Review Focus 2): a `cyp-other123` entry is never paired; deadline → `timeout`.
  - `test_qr_secret_only_in_qr_event`: capture all output (JSON and human runs); the password string occurs only inside the `qr` event's `payload`; in human mode it never occurs.
  - `test_qr_browser_unavailable_prints_path` (Review Focus 3): `browser` returns False → human output contains the page path.
  - `test_json_mode_writes_no_file`: `write_file=False` → `qr.page is None`, no `cyp-connect-*` dir created in a patched temp dir.
  - `test_mdns_failure` (Review Focus 4): `mdns check` raises `adb.AdbError("adb timed out…")` → `mdns_unavailable`, exit 2, no traceback.
  - `test_page_deleted_on_interrupt` (Review Focus 5): `sleep` raises `KeyboardInterrupt` on first poll → exit 130, `interrupted`, the page file no longer exists; same on success and on `timeout`.
  - `test_usb_sequence`: `devices` returns `unauthorized` twice then `device` → events `usb_unauthorized` once, then `connected`.
  - `test_usb_nothing_runs_os_diagnosis_once`: no rows; patched diagnosis runner returns the WPD sample → `usb_debugging_off` emitted once, then `timeout`.
  - `test_code_from_pipe`: `interactive=False`, `stdin=io.StringIO("123456\n")` → `adb pair host:port 123456`; the code never appears in output. `"12a456"` → `code_invalid`.
  - `test_render_page`: `render_page(svg, "es")` contains `PAGE_TEXT["es"]["title"]`, the svg, every `BRAND_NOTES["es"]` value, no `<script`, no external resources (`src=`/`href=` to `http`); `lang="es"` attribute on `<html>`.
  - `CommandTest.test_connect_parser`: `phone.build_parser().parse_args(["connect", "--qr", "--json"])` and `["--json", "connect", "--usb"]` both parse; `--qr --usb` together exits with argparse error.
  - `CommandTest.test_version`: `phone.VERSION == "0.4.0"`.
- [ ] **Step 2: Run** `python -m unittest tests.test_connect -v` → new tests FAIL.
- [ ] **Step 3: Implement** `Reporter`, `render_page`, `write_page`, `run_connect` and `cmd_connect` (maps args: `method` from the group, `write_file = not args.json`, `open_browser = not (args.no_browser or args.json)`, `lang = pick_lang(args.lang)`); register `connect` in `build_parser` after `doctor`. Page: inline CSS only, the QR at least 280 px, numbered steps, a collapsible brand notes section (`<details>`), the USB box.
- [ ] **Step 4: Run** the full suite `python -m unittest discover -s tests -v` → PASS (existing tests untouched, including `test_phone.py` doctor output expectations — update any that assert the old "Connect the phone by USB" hint).
- [ ] **Step 5: Smoke** `python tools/phone.py connect --help` and `python tools/phone.py --version` → shows the options and `CleanYourPhone 0.4.0`. Without adb on PATH: `python tools/phone.py connect --qr` → `adb_missing` text with the Windows hint, exit code 2.
- [ ] **Step 6: Commit** `tools: add connect with QR pairing and USB diagnosis`.

### Task 5: The guided skill and its references

**Files:**
- Rewrite: `SKILL.md`
- Create: `references/connect.md`, `references/triage.md`, `references/recovery.md`, `references/dns.md`, `references/manual-adb.md`, `references/feedback.md`
- Modify: `MANIFEST.in` if needed so `references/` ships in the sdist
- Test: `tests/test_skill.py`

**Interfaces:**
- Consumes: the `connect` options and event codes above; existing commands (`doctor`, `probe`, `backup`, `bench`, `plan`, `disable`, `verify`, `restore`, `report`, `protected`, `dns`).

Content rules (spec §4–§5):
- Frontmatter `name: cleanyourphone`; `description:` begins `Use when` and names only situations (debloat, slow phone, battery drain, ads/telemetry, old Android phone, no root, nothing uninstalled).
- Sections in order: what this is (3 lines) → How to talk to the person → Rules → Get ready (CLI install: `cleanyourphone --version`, else `python -m pip install --user cleanyourphone` or `pipx install cleanyourphone`; Python missing on Windows → `winget install Python.Python.3.12`; repo checkout → `python tools/phone.py`) → `## Step 1 of 7 — Prepare` … `## Step 7 of 7 — Finish` → Stop conditions → Where to look next.
- Each step has four labelled lines: **Say**, **Run**, **Done when**, **If it fails**.
- Step 2 tells the agent: ask the Android version first (Settings → About phone → Android version); walk the person to "Pair device with QR code" *before* running `connect --qr`; never run bare `connect` from a non-interactive shell; on `timeout` run it again; Android 10 or older or "not sure" → `connect --usb`; `--code` digits are piped, never put in argv.
- Step 5 asks only the questions relevant to packages in this phone's plan, one per message.
- The protected list is not copied; the skill says run `cleanyourphone protected`.
- Missing reference file → read `https://raw.githubusercontent.com/jparedesDS/cleanyourphone/main/references/<file>`.
- Move, do not lose: every rule and command in the current `SKILL.md` lands either in the new `SKILL.md` or in one reference file (triage guide → `triage.md`; raw backup/bench/disable commands → `manual-adb.md`; Phase 4 → `dns.md`; "If something breaks" + manual undo → `recovery.md`; optional feedback → `feedback.md`; brand Developer-options paths, the two-ports explanation and the error table → `connect.md`).

- [ ] **Step 1: Write the failing tests** in `tests/test_skill.py`:
  - `test_frontmatter`: `name` is `cleanyourphone`; `description` starts with `Use when`; description ≤ 500 chars.
  - `test_length_budget`: `SKILL.md` ≤ 220 lines.
  - `test_seven_steps`: headings `## Step 1 of 7` … `## Step 7 of 7` present in order; each step section contains `**Say**`, `**Run**`, `**Done when**`, `**If it fails**`.
  - `test_reference_links_exist`: every `references/*.md` linked from `SKILL.md` exists, and every file in `references/` is linked.
  - `test_no_protected_copy`: `SKILL.md` contains none of `com.android.providers`, `com.google.android.gsf`, `com.android.se`.
  - `test_rules_kept`: `SKILL.md` contains `pm disable-user --user 0`, `backup`, `verify`, `restore`, `cleanyourphone protected`, `5`-package batch rule text "at most 5", and "Wireless debugging" closing.
  - `test_connect_guidance`: `SKILL.md` contains `connect --qr`, `connect --usb`, and does not contain the bare line `cleanyourphone connect` without a method flag inside Step 2's **Run**.
- [ ] **Step 2: Run** `python -m unittest tests.test_skill -v` → FAIL.
- [ ] **Step 3: Write** `references/*.md` first (moving content), then the new `SKILL.md`.
- [ ] **Step 4: Run** `python -m unittest discover -s tests -v` → PASS.
- [ ] **Step 5: Dry-read check.** Dispatch a fresh subagent with only `SKILL.md` and the instruction "You are an agent helping a non-technical person with an Android 10 Xiaomi; list every point where you would not know what to do or say next." Fix every gap it reports that the spec covers; note the rest in the PR.
- [ ] **Step 6: Commit** `skill: rewrite SKILL.md as a guided 7-step route`.

### Task 6: Human docs, prompts and README

**Files:**
- Rewrite: `docs/CONNECT.md` (keep the path; QR first via `connect --qr`, USB second via `connect --usb`, manual pairing last; link to `references/connect.md` for agent detail instead of repeating the error table)
- Modify: `PROMPT.md`, `PROMPT.es.md` (model + "read SKILL.md and follow it" + non-negotiables; the USB "before you start" block replaced by "your agent will guide you"), `README.md`, `README.es.md` (Quick start: connect step uses `connect`; one-line skill install options only where verified against the agent's current docs), `docs/CLI.md` (`connect` section), `docs/TROUBLESHOOTING.md` (connection rows point to `connect`), `CHANGELOG.md` (`## 0.4.0` entry: connect, QR, USB diagnosis, guided skill, references; "USB not tested on Android 8–10; reports welcome"), `AGENTS.md`/`CLAUDE.md` repo map (`tools/connect.py`, `tools/qr.py`, `references/`)
- Test: `tests/test_docs.py`

- [ ] **Step 1: Write the failing tests** in `tests/test_docs.py`:
  - `test_connect_guide_leads_with_qr`: in `docs/CONNECT.md` the first occurrence of `connect --qr` comes before the first `adb pair`.
  - `test_prompts_point_to_skill`: `PROMPT.md` and `PROMPT.es.md` contain `SKILL.md` and no `Build number` instructions.
  - `test_changelog_has_040`: `CHANGELOG.md` contains `## 0.4.0`.
  - existing `test_public_install_uses_pypi` still passes.
- [ ] **Step 2: Run** → FAIL. **Step 3: Edit** the docs. **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `docs: lead the connection guide and prompts with connect`.

### Task 7: Branch review and PR (stop here)

- [ ] **Step 1:** `python -m unittest discover -s tests -v`, `python tools/phone.py validate`, `python -m build` (sdist + wheel) and install the wheel in a fresh venv: `cleanyourphone --version` → `0.4.0`; `python -c "import cleanyourphone.qr, cleanyourphone._vendor.qrcodegen"` → ok; the sdist contains `references/` and `THIRD_PARTY_NOTICES.md`.
- [ ] **Step 2:** Whole-branch review (superpowers:requesting-code-review); fix findings.
- [ ] **Step 3:** Ask the maintainer before pushing; then push the branch and open the PR with the device-test checklist from the spec (QR on Android 11 and 16, quick USB message check, first-timer run). **Do not tag or publish.**

---

## Part B: App (repo `cleanyourphone-app`, branch `feat/qr-connect`)

### Task 8: Streaming CLI call and connect events

**Files:**
- Modify: `src/cleanyourphone_app/services/cli.py`, `src/cleanyourphone_app/domain/models.py`, `tests/fakes/fake_cli.py` (a `connect` command that emits NDJSON from `$FAKE_CLI_CONNECT_SCRIPT`, one event per line with a small delay)
- Test: `tests/test_cli.py`, `tests/test_models.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) ConnectEvent(event: str, message: str, next: str, serial: str | None = None, transport: str | None = None, model: str | None = None, modules: tuple[tuple[int, ...], ...] | None = None, devices: tuple[dict, ...] = ())` with `ConnectEvent.from_dict(d) -> ConnectEvent` (rejects unknown `event` codes not in `CONNECT_EVENTS`, non-square or non-0/1 `modules`; drops `payload`).
  - `CONNECT_EVENTS: frozenset[str]` (the event-code list).
  - `CliClient.stream(args: Sequence[str], on_line: Callable[[str], None], cancel: threading.Event, timeout: float) -> int` (Popen, line-by-line, `CREATE_NO_WINDOW`, kills the process on cancel or timeout, returns exit code; `-1` when cancelled).
  - `CliClient.connect(method: Literal["qr", "usb"], on_event: Callable[[ConnectEvent], None], cancel: threading.Event, timeout: float = 95) -> int` runs `--json connect --<method> --no-browser --timeout 90`.

- [ ] **Step 1: Failing tests:** event order delivered as emitted; `payload` never stored on `ConnectEvent`; malformed line → `CliProtocolError`; cancel mid-stream returns `-1` and the fake process is gone; serial prefix applied like `run`.
- [ ] **Step 2: Run** `python -m pytest tests/test_cli.py tests/test_models.py -q` → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `cli: stream connect events from the sidecar`.

### Task 9: QR widget and connect page

**Files:**
- Create: `src/cleanyourphone_app/ui/widgets/qr_view.py`
- Modify: `src/cleanyourphone_app/ui/pages/connect.py`, `src/cleanyourphone_app/i18n/en.json`, `src/cleanyourphone_app/i18n/es.json`
- Test: `tests/test_ui_connect.py`, `tests/test_i18n.py`

**Interfaces:**
- Consumes: Task 8 `CliClient.connect`, `ConnectEvent`.
- Produces: `QrView(QWidget)` with `set_modules(modules: tuple[tuple[int, ...], ...] | None) -> None` (paints black-on-white with a 4-module quiet zone, min 280×280, cleared on `None`); i18n keys `connect.qr_title`, `connect.qr_steps`, `connect.qr_start`, `connect.qr_waiting`, `connect.code_title`, and `connect.event.<code>` for every code in `CONNECT_EVENTS`.

Page layout: tabs become **Wi-Fi (QR)** (index 0), **Wi-Fi (code)** (index 1, the existing tab unchanged), **USB** (index 2, existing device chooser kept). QR tab: steps, "Show QR code" button → background `connect("qr")`, `QrView` filled on the `qr` event, status line from `connect.event.<code>`, retry on `timeout`, "Use USB instead" on `mdns_unavailable`/`pair_failed`. USB tab: the existing Connect button first tries `connect("usb")` and shows each event's i18n text; on `connected` it records the device exactly as today. `select_tab("usb")` and `select_tab("wifi")` keep working (wifi → index 0). Leaving the page or closing the window sets the cancel event.

- [ ] **Step 1: Failing tests:** a fake `connect` emitting `qr` then `connected` fills the QR view and moves on with `transport=wifi`; `timeout` shows the retry button; leaving the page cancels; `usb_debugging_off` shows its Spanish text with the language set to `es`; en/es key parity for every `connect.event.*`; the pairing-code path tests still pass with the new tab index.
- [ ] **Step 2: Run** `python -m pytest tests/test_ui_connect.py tests/test_i18n.py -q` → FAIL. **Step 3: Implement.** **Step 4: Run** `python -m pytest -q` → PASS.
- [ ] **Step 5: Commit** `connect: pair by QR and explain USB problems`.

### Task 10: Prepare the app release (no pin yet)

- [ ] **Step 1:** `__version__ = "0.3.0"` in `version.py` (+ `tests/test_version.py` expectation), README/README.es connect section describes QR first; keep `scripts/build-cli-sidecar.ps1` at `v0.3.4` until Task 11.
- [ ] **Step 2:** `python -m pytest -q` → PASS. Whole-branch review; fix findings.
- [ ] **Step 3:** Ask the maintainer before pushing; open the PR marked "waiting for CLI v0.4.0".

---

## Gate: maintainer device test

Stop. The maintainer runs, on Windows with current Platform-Tools and a build of the branch:
(a) `cleanyourphone connect --qr` on the Android 11 and the Android 16 phone; (b) `connect --usb` once with the "Allow USB debugging?" prompt not yet accepted (expect `usb_unauthorized`) and once with USB debugging off (expect `usb_debugging_off`); (c) a first-timer run of the new skill with an agent. Results go in the CLI PR. Fix anything found before continuing.

## Task 11: Release (only after the maintainer's go-ahead)

- [ ] **Step 1:** Merge the CLI PR; follow `docs/RELEASING.md` for `v0.4.0` (tag, GitHub release, PyPI trusted publishing, website sync).
- [ ] **Step 2:** In the app branch, set `$CliVersion = "v0.4.0"` in `scripts/build-cli-sidecar.ps1`, run the contract tests against the real sidecar (`tests/test_cli_contract.py`) and the app build script; refresh the connect screenshots in `docs/images/`.
- [ ] **Step 3:** Merge the app PR and release `0.3.0` following the app's existing release process; record the installer checksum as previous releases did.
