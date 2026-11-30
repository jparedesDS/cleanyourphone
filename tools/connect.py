"""`cleanyourphone connect`: pair a phone by QR (Wi-Fi) or diagnose a USB cable connection.

The top half is pure parsing; the flow (`run_connect`) is further down. Nothing here changes the
phone, makes a network call of its own or opens a listening socket.
"""

from __future__ import annotations

import getpass
import glob
import html
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, TextIO, Tuple

try:  # imported as tools.connect
    from . import adb, brand_text, connect_text, qr
except ImportError:  # run from tools/
    import adb  # type: ignore
    import brand_text  # type: ignore
    import connect_text  # type: ignore
    import qr  # type: ignore

MIN_WIFI_ADB = (31, 0, 0)

ANDROID_VENDOR_IDS = frozenset(
    {
        "18d1",  # Google
        "04e8",  # Samsung
        "2717",  # Xiaomi
        "2a70",  # OnePlus
        "22b8",  # Motorola
        "22d9",  # OPPO / realme
        "12d1",  # Huawei
        "0fce",  # Sony
        "1004",  # LG
        "0bb4",  # HTC
        "2d95",  # vivo
        "29a9",  # Nothing
    }
)

_VERSION_RE = re.compile(r"^Version\s+(\d+)\.(\d+)\.(\d+)", re.MULTILINE)


def parse_adb_version(text: str) -> Optional[Tuple[int, int, int]]:
    """Platform-Tools version from the `Version X.Y.Z-...` line of `adb version`."""
    match = _VERSION_RE.search(text or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


@dataclass(frozen=True)
class MdnsEntry:
    name: str
    service: str
    host: str
    port: int


def parse_mdns(text: str) -> List[MdnsEntry]:
    """Parse `adb mdns services`; malformed lines are skipped."""
    found: List[MdnsEntry] = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) != 3 or not parts[1].startswith("_"):
            continue
        name, service, address = parts
        host, sep, port = address.rpartition(":")
        if not sep or not host or not port.isdigit():
            continue
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]
        found.append(MdnsEntry(name, service.rstrip("."), host, int(port)))
    return found


def usb_code(row: Dict[str, str]) -> str:
    state = row.get("state", "")
    if state == "device":
        return "connected"
    if state == "unauthorized":
        return "usb_unauthorized"
    if state == "offline":
        return "usb_offline"
    if state == "no" and (row.get("details") or "").startswith("permissions"):
        return "usb_no_permission"
    return "usb_offline"


def _model(row: Dict[str, str]) -> str:
    match = re.search(r"\bmodel:(\S+)", row.get("details") or "")
    return match.group(1) if match else ""


def _is_mdns_serial(serial: str) -> bool:
    return "._adb-tls-connect" in serial


def _is_ip_serial(serial: str) -> bool:
    return ":" in serial and not _is_mdns_serial(serial)


def online_phones(rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Rows in state `device`. A Wi-Fi IP:port row and an mDNS row of the same model collapse
    into one (the IP:port row is kept). USB rows are never collapsed."""
    online = [row for row in rows if row.get("state") == "device"]
    ip_models = {_model(row) for row in online if _is_ip_serial(row["serial"]) and _model(row)}
    kept: List[Dict[str, str]] = []
    for row in online:
        if _is_mdns_serial(row["serial"]):
            model = _model(row)
            if model and model in ip_models:
                continue
        kept.append(row)
    return kept


def phone_label(row: Dict[str, str]) -> Dict[str, str]:
    serial = row.get("serial", "")
    wifi = ":" in serial or "._adb-tls-connect" in serial
    return {"serial": serial, "model": _model(row), "transport": "wifi" if wifi else "usb"}


def _adb_entry(entry: Dict[str, Any]) -> bool:
    cls = str(entry.get("Class") or "").lower()
    name = str(entry.get("FriendlyName") or "").lower()
    return "android" in cls or "adb" in name


_NON_PHONE_WPD = ("card reader", "sd card", "memory card", "camera", "printer", "scanner", "webcam", "reader")


def diagnose_windows(pnp_json: str) -> str:
    """Classify `Get-PnpDevice ... | ConvertTo-Json` output."""
    try:
        data = json.loads(pnp_json) if (pnp_json or "").strip() else []
    except ValueError:
        return "usb_not_seen"
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return "usb_not_seen"
    entries = [item for item in data if isinstance(item, dict)]

    def code(entry: Dict[str, Any]) -> int:
        try:
            return int(entry.get("ConfigManagerErrorCode") or 0)
        except (TypeError, ValueError):
            return 0

    if any(_adb_entry(entry) and code(entry) != 0 for entry in entries):
        return "usb_driver_missing"
    if any(_adb_entry(entry) for entry in entries):
        return "usb_not_seen"
    for entry in entries:
        name = str(entry.get("FriendlyName") or "").lower()
        if str(entry.get("Class") or "").upper() == "WPD" and not any(w in name for w in _NON_PHONE_WPD):
            return "usb_debugging_off"
    return "usb_not_seen"


def diagnose_macos(profiler_text: str) -> str:
    """Classify `system_profiler SPUSBDataType` output."""
    for match in re.finditer(r"Vendor ID:\s*0x([0-9a-fA-F]{4})", profiler_text or ""):
        if match.group(1).lower() in ANDROID_VENDOR_IDS:
            return "usb_debugging_off"
    return "usb_not_seen"


def diagnose_linux(vendor_ids: List[str]) -> str:
    """Classify the USB vendor ids found in sysfs / lsusb."""
    if any((vid or "").strip().lower() in ANDROID_VENDOR_IDS for vid in vendor_ids):
        return "usb_debugging_off"
    return "usb_not_seen"


# --- The connect flow ------------------------------------------------------------------------------

METHODS = ("auto", "qr", "usb", "code")
POLL_SECONDS = 1.5
USB_DIAGNOSE_AFTER = 6.0  # seconds with no `adb devices` rows before asking the OS what it sees
CONNECT_GRACE = 15.0  # a phone that paired just before the deadline still gets this long to connect
STEP_TIMEOUT = 30  # one adb call (mdns, pair, connect)
DEVICES_TIMEOUT = 10  # one `adb devices -l`
PAIRING_SERVICE = "_adb-tls-pairing._tcp"
CONNECT_SERVICE = "_adb-tls-connect._tcp"
METHOD_PROMPT = "Wi-Fi QR (Android 11+) or cable? [q/u] "
CODE_PROMPT = "Pairing code (six digits, not shown): "
CODE_HINT = "On the phone: Developer options, Wireless debugging, Pair device with pairing code."

WINDOWS_USB_QUERY = (
    "Get-PnpDevice -PresentOnly | Where-Object { $_.Class -in 'WPD','AndroidUsbDeviceClass','USB' } "
    "| Select-Object Class,FriendlyName,ConfigManagerErrorCode | ConvertTo-Json"
)


class Reporter:
    """Writes one event per state change: plain lines for people, or one JSON line (NDJSON).

    Human mode never prints `payload` or `modules` (they hold the pairing password)."""

    def __init__(self, json_mode: bool, stream: Optional[TextIO] = None) -> None:
        self.json_mode = json_mode
        self.stream = stream if stream is not None else sys.stdout

    def _line(self, text: str, stream: Optional[TextIO] = None, end: str = "\n") -> None:
        stream = stream or self.stream
        stream.write(text + end)
        stream.flush()

    def emit(
        self, code: str, *, human_lines: Tuple[str, ...] = (), next_step: Optional[str] = None, **fields: Any
    ) -> None:
        message, default_next = connect_text.MESSAGES[code]
        next_step = default_next if next_step is None else next_step
        if self.json_mode:
            self._line(json.dumps({"event": code, "message": message, "next": next_step, **fields}))
            return
        self._line(message)
        if fields.get("install"):
            self._line(f"Install: {fields['install']}")
        for number, label in enumerate(fields.get("devices") or [], 1):
            self._line(f"  {number}. {label['model'] or 'unknown model'} ({label['transport']}, {label['serial']})")
        if code == "connected" and fields.get("serial"):
            self._line(f"Phone: {fields.get('model') or 'unknown model'} ({fields.get('transport')}, {fields['serial']})")
        for line in human_lines:
            self._line(line)
        if next_step:
            self._line(f"Next: {next_step}")

    def prompt(self, text: str) -> None:
        """A question for a person at a terminal; kept off stdout in JSON mode."""
        self._line(text, stream=sys.stderr if self.json_mode else None, end="")


def render_page(svg: str, lang: str) -> str:
    """The self-contained local page: inline CSS and SVG, no script, nothing from the network."""
    lang = lang if lang in connect_text.PAGE_TEXT else "en"
    text = {key: html.escape(value) for key, value in connect_text.PAGE_TEXT[lang].items()}
    notes = "".join(f"<li>{html.escape(note)}</li>" for note in connect_text.BRAND_NOTES[lang].values())
    usb_steps = [part for part in re.split(r"\s*\d+\.\s+", connect_text.PAGE_TEXT[lang]["usb_steps"]) if part.strip()]
    usb = "".join(f"<li>{html.escape(step)}</li>" for step in usb_steps)
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="referrer" content="no-referrer">
<title>{text["title"]}</title>
<style>
:root {{ color-scheme: light dark; --bg: #f6f7f9; --fg: #16181d; --muted: #4a505c; --card: #ffffff; --line: #d9dde3; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --bg: #121418; --fg: #eceef2; --muted: #b4bac4; --card: #1c1f25; --line: #343944; }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--fg);
  font: 18px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
main {{ max-width: 760px; margin: 0 auto; padding: 32px 16px 48px; }}
h1 {{ font-size: 2rem; margin: 0 0 8px; }}
h2 {{ font-size: 1.2rem; margin: 0 0 8px; }}
.intro, .after {{ color: var(--muted); }}
.qr {{ display: flex; justify-content: center; margin: 24px 0; }}
.qr svg {{ width: 320px; height: 320px; background: #fff; border-radius: 12px; }}
ol.steps {{ padding-left: 1.4em; }}
ol.steps li {{ margin: 0 0 12px; }}
details, .usb {{ background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 16px 20px; margin: 20px 0; }}
summary {{ cursor: pointer; font-weight: 600; }}
details li, .usb li {{ margin: 8px 0; }}
</style>
</head>
<body>
<main>
<h1>{text["title"]}</h1>
<p class="intro">{text["intro"]}</p>
<div class="qr" role="img" aria-label="QR code">{svg}</div>
<ol class="steps">
<li>{text["step_dev_options"]}</li>
<li>{text["step_wireless"]}</li>
<li>{text["step_scan"]}</li>
</ol>
<p class="after">{text["after_scan"]}</p>
<details>
<summary>{text["brand_title"]}</summary>
<ul>{notes}</ul>
</details>
<section class="usb">
<h2>{text["usb_title"]}</h2>
<ol>{usb}</ol>
</section>
</main>
</body>
</html>
"""


def write_page(svg: str, lang: str) -> Path:
    """Write the page into a fresh private temp directory. The caller deletes it (it holds the password)."""
    directory = Path(tempfile.mkdtemp(prefix="cyp-connect-"))
    path = directory / "connect.html"
    try:
        path.write_text(render_page(svg, lang), encoding="utf-8")
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return path


def _remove_page(path: Optional[Path]) -> None:
    if path is None:
        return
    try:
        path.unlink()
    except OSError:
        pass
    if path.parent.name.startswith("cyp-connect-"):
        shutil.rmtree(path.parent, ignore_errors=True)


def _os_usb_listing(system: str) -> str:
    """Ask the OS (read-only) which USB devices it sees. Linux returns one vendor id per line."""
    try:
        if system == "Windows":
            command = ["powershell", "-NoProfile", "-Command", WINDOWS_USB_QUERY]
        elif system == "Darwin":
            command = ["system_profiler", "SPUSBDataType"]
        else:
            ids = []
            for name in glob.glob("/sys/bus/usb/devices/*/idVendor"):
                try:
                    ids.append(Path(name).read_text(encoding="ascii", errors="replace").strip())
                except OSError:
                    continue
            return "\n".join(ids)
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _diagnose_usb(system: str) -> str:
    text = _os_usb_listing(system)
    if system == "Windows":
        return diagnose_windows(text)
    if system == "Darwin":
        return diagnose_macos(text)
    return diagnose_linux(text.split())


class _Run:
    """State of one `connect` run."""

    def __init__(self, **options: Any) -> None:
        self.__dict__.update(options)
        self.page: Optional[Path] = None
        self.deadline = 0.0

    def waiting(self) -> bool:
        return self.clock() < self.deadline

    def fail(self, code: str, **fields: Any) -> int:
        self.reporter.emit(code, **fields)
        return 2

    def done(self, row: Dict[str, str]) -> int:
        hints = _brand_hints(self, row)
        lines = tuple(f"HINT: {hint['message']} Next: {hint['next']}" for hint in hints)
        self.reporter.emit("connected", human_lines=lines, hints=hints, **phone_label(row))
        return 0

    def is_interactive(self) -> bool:
        if self.interactive is not None:
            return bool(self.interactive)
        try:
            return bool(self.stdin.isatty())
        except (AttributeError, ValueError):
            return False


def _brand_hints(run: _Run, row: Dict[str, str]) -> List[Dict[str, str]]:
    """Brand hints for the connected phone from one shell call; any failure means no hints."""
    try:
        result = adb.adb_run(["shell", brand_text.PROPS_COMMAND], serial=row.get("serial") or None,
                             timeout=_step(run, 5))
        if result.returncode != 0:
            return []
        fields, props = brand_text.parse_props(result.stdout or "")
        return brand_text.brand_hints(fields, props)
    except Exception:  # a failed read must never fail the connect
        return []


def _step(run: _Run, cap: int = STEP_TIMEOUT) -> int:
    """Timeout for one adb call: `cap`, but never past the run's deadline once one is set."""
    if not run.deadline:
        return cap
    return max(1, min(cap, int(run.deadline - run.clock())))


def _rows(run: _Run) -> List[Dict[str, str]]:
    try:
        return adb.devices(timeout=_step(run, DEVICES_TIMEOUT))
    except adb.AdbError:
        return []


def _services(run: _Run) -> List[MdnsEntry]:
    try:
        return parse_mdns(adb.adb_run(["mdns", "services"], timeout=_step(run)).stdout or "")
    except adb.AdbError:
        return []


def _mdns_ok(run: _Run) -> bool:
    try:
        result = adb.adb_run(["mdns", "check"], timeout=_step(run))
    except adb.AdbError:
        return False
    text = f"{result.stdout or ''}\n{result.stderr or ''}".lower()
    return result.returncode == 0 and "unavailable" not in text and "error" not in text


def _address(host: str, port: int) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def _finish_online(run: _Run, rows: List[Dict[str, str]], host: Optional[str] = None) -> Optional[int]:
    """Exit code when a phone is online (connected or multiple_devices), else None."""
    online = online_phones(rows)
    if not online:
        return None
    if run.serial:
        chosen = [row for row in online if row["serial"] == run.serial]
        if chosen:
            return run.done(chosen[0])
    if host:
        mine = [row for row in online if row["serial"].startswith((f"{host}:", f"[{host}]:"))]
        if mine:
            return run.done(mine[0])
    if len(online) == 1:
        return run.done(online[0])
    return run.fail("multiple_devices", devices=[phone_label(row) for row in online])


def _ask_method(run: _Run) -> Optional[str]:
    if not run.is_interactive():
        return None
    for _ in range(3):
        run.reporter.prompt(METHOD_PROMPT)
        answer = run.stdin.readline()
        if not answer:
            return None
        answer = answer.strip().lower()
        if answer in ("q", "qr", "w", "wifi", "wi-fi"):
            return "qr"
        if answer in ("u", "usb", "c", "cable"):
            return "usb"
    return None


def _wait_for_service(run: _Run, match: Callable[[MdnsEntry], bool]) -> Optional[MdnsEntry]:
    while run.waiting():
        for entry in _services(run):
            if match(entry):
                return entry
        run.sleep(POLL_SECONDS)
    return None


def _pair_and_connect(run: _Run, entry: MdnsEntry, secret: str) -> int:
    """`adb pair` the advertised service, then wait for the phone to come online over Wi-Fi.

    The secret is passed only to adb; adb errors (whose text can contain the command) are dropped.
    A phone that showed up just before the deadline still gets CONNECT_GRACE to pair and connect."""
    run.deadline = max(run.deadline, run.clock() + CONNECT_GRACE)
    try:
        result = adb.adb_run(["pair", _address(entry.host, entry.port), secret], timeout=_step(run))
        paired = "Successfully paired" in f"{result.stdout or ''}{result.stderr or ''}"
    except adb.AdbError:
        paired = False
    if not paired:
        return run.fail("pair_failed")
    run.reporter.emit("paired")
    run.deadline = max(run.deadline, run.clock() + CONNECT_GRACE)
    tried = set()
    while run.waiting():
        finished = _finish_online(run, _rows(run), host=entry.host)
        if finished is not None:
            return finished
        for service in _services(run):
            target = (service.host, service.port)
            if service.service == CONNECT_SERVICE and service.host == entry.host and target not in tried:
                tried.add(target)
                try:
                    adb.adb_run(["connect", _address(*target)], timeout=_step(run))
                except adb.AdbError:
                    pass
                break
        run.sleep(POLL_SECONDS)
    return run.fail("connect_failed")


def _connect_qr(run: _Run) -> int:
    if not _mdns_ok(run):
        return run.fail("mdns_unavailable")
    name, password = qr.new_pairing_secret()
    payload = qr.adb_pairing_payload(name, password)
    modules = qr.qr_modules(payload)
    lines: List[str] = []
    if run.write_file:
        run.page = write_page(qr.qr_svg(modules), run.lang)
        opened = False
        if run.open_browser:
            try:
                opened = bool(run.browser(run.page.as_uri()))
            except Exception:  # noqa: BLE001 - no usable browser is a normal case, not a crash
                opened = False
        prefix = "The page is open in your browser: " if opened else "Open this file in your browser: "
        lines.append(prefix + str(run.page))
    page = str(run.page) if run.page else None
    run.reporter.emit("qr", payload=payload, modules=modules, page=page, human_lines=tuple(lines))
    run.reporter.emit("waiting_scan")
    entry = _wait_for_service(run, lambda item: item.service == PAIRING_SERVICE and item.name == name)
    if entry is None:
        return run.fail("timeout")
    return _pair_and_connect(run, entry, password)


def _read_code(run: _Run) -> str:
    try:
        if run.is_interactive():
            text = getpass.getpass(CODE_PROMPT)
        else:
            text = run.stdin.readline()
    except EOFError:
        text = ""
    return (text or "").strip().replace(" ", "")


def _connect_code(run: _Run) -> int:
    if not _mdns_ok(run):
        return run.fail("mdns_unavailable")
    run.reporter.emit("code_waiting", human_lines=(CODE_HINT,))
    code = _read_code(run)
    if not re.fullmatch(r"[0-9]{6}", code):
        return run.fail("code_invalid")
    entry = _wait_for_service(run, lambda item: item.service == PAIRING_SERVICE)
    if entry is None:
        return run.fail("timeout")
    return _pair_and_connect(run, entry, code)


def _restart_server(run: _Run) -> None:
    for command in (["kill-server"], ["start-server"]):
        try:
            adb.adb_run(command, timeout=_step(run))
        except adb.AdbError:
            pass


def _connect_usb(run: _Run) -> int:
    run.reporter.emit("usb_waiting")
    start = run.clock()
    last = "usb_waiting"
    diagnosed = restarted = False
    while run.waiting():
        rows = _rows(run)
        finished = _finish_online(run, rows)
        if finished is not None:
            return finished
        code = last
        # Wi-Fi rows (IP:port, mDNS) say nothing about the cable; a stale offline one must not
        # read as `usb_offline` or restart the adb server.
        cabled = [row for row in rows if phone_label(row)["transport"] == "usb"]
        if cabled:
            code = usb_code(cabled[0])
        elif not diagnosed and run.clock() - start >= USB_DIAGNOSE_AFTER:
            diagnosed = True
            code = _diagnose_usb(run.system)
        if code != last:
            run.reporter.emit(code)
            last = code
        if code == "usb_offline" and not restarted:
            restarted = True
            _restart_server(run)
        run.sleep(POLL_SECONDS)
    return run.fail("timeout", method="usb", next_step=connect_text.USB_TIMEOUT_NEXT)


def _connect(run: _Run, method: str) -> int:
    install = connect_text.install_hint(run.system)
    if not adb.ADB:
        return run.fail("adb_missing", install=install)
    try:
        version_run = adb.adb_run(["version"], timeout=STEP_TIMEOUT)
    except adb.AdbError:
        return run.fail("adb_missing", install=install)
    version = parse_adb_version(f"{version_run.stdout or ''}\n{version_run.stderr or ''}")
    finished = _finish_online(run, _rows(run))
    if finished is not None:
        return finished
    if method == "auto":
        method = _ask_method(run) or ""
        if not method:
            return run.fail("choose_method")
    if method in ("qr", "code") and version is not None and version < MIN_WIFI_ADB:
        return run.fail("adb_too_old", install=install)
    run.deadline = run.clock() + run.timeout
    return {"qr": _connect_qr, "usb": _connect_usb, "code": _connect_code}[method](run)


def run_connect(
    method: str,
    *,
    reporter: Reporter,
    lang: str,
    timeout: float = 90,
    open_browser: bool = True,
    write_file: bool = True,
    serial: Optional[str] = None,
    interactive: Optional[bool] = None,
    stdin: Optional[TextIO] = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    system: str = platform.system(),
    browser: Callable[[str], bool] = webbrowser.open,
) -> int:
    """Connect one phone. Exit 0 connected, 2 needs the person, 130 interrupted.

    `stdin` defaults to `sys.stdin` at call time. The local page (it holds the pairing password)
    is always deleted before returning."""
    if method not in METHODS:
        raise ValueError(f"unknown connect method: {method}")
    run = _Run(
        reporter=reporter, lang=lang, timeout=timeout, open_browser=open_browser, write_file=write_file,
        serial=serial, interactive=interactive, stdin=sys.stdin if stdin is None else stdin,
        clock=clock, sleep=sleep, system=system, browser=browser,
    )
    try:
        return _connect(run, method)
    except KeyboardInterrupt:
        reporter.emit("interrupted")
        return 130
    finally:
        _remove_page(run.page)
