"""Small output helpers shared by the CleanYourPhone CLI."""

from __future__ import annotations

import json
import sys
from typing import Any, Iterable, List, Sequence

ANDROID_5_TEXT = "Android 5: CleanYourPhone can only show a report on this phone; it cannot turn apps off without root."
OLDER_THAN_5_TEXT = (
    "This phone is older than Android 5: CleanYourPhone can only show a report on this phone; "
    "it cannot turn apps off without root."
)
UNKNOWN_ANDROID_TEXT = "cannot read the Android version (ro.build.version.sdk). Refusing to change packages."
ANDROID_6_7_LABEL = "Android 6–7: not yet tested on a real phone"
ANDROID_6_7_LABEL_ES = "Android 6–7: aún no probado en un móvil real"
USB_HINT = "Android 10 or older: use a USB cable (wireless pairing needs Android 11)."
MIN_WRITE_SDK = 23  # Android 6
TESTED_SDK = 26  # Android 8: the oldest level tested on a real phone


def android_refusal(sdk: int) -> str:
    """Why packages cannot be changed on this Android level, or '' when they can."""
    if sdk <= 0:
        return UNKNOWN_ANDROID_TEXT
    if sdk < 21:
        return OLDER_THAN_5_TEXT
    if sdk < MIN_WRITE_SDK:
        return ANDROID_5_TEXT
    return ""


def die(message: str, code: int = 2) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(code)


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def print_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> None:
    rows = [[str(cell) for cell in row] for row in rows]
    if not rows:
        print("(none)")
        return
    widths: List[int] = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            if index < len(widths):
                widths[index] = max(widths[index], len(cell))
    print("  ".join(header.ljust(widths[index]) for index, header in enumerate(headers)))
    print("  ".join("-" * width for width in widths))
    for row in rows:
        print("  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)))
