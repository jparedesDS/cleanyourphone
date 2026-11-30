"""QR helpers for ADB wireless pairing. Stdlib plus the vendored encoder in `_vendor/`."""

from __future__ import annotations

import secrets
import string
from typing import List, Tuple

try:  # imported as tools.qr
    from ._vendor import qrcodegen
except ImportError:  # run from tools/
    from _vendor import qrcodegen  # type: ignore

_ALPHABET = string.ascii_letters + string.digits
_FORBIDDEN = set(';:\\,"')


def new_pairing_secret() -> Tuple[str, str]:
    """Return a random (name, password) pair for `adb pair` over Wi-Fi."""
    name = "cyp-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))
    password = "".join(secrets.choice(_ALPHABET) for _ in range(10))
    return name, password


def adb_pairing_payload(name: str, password: str) -> str:
    """Build the text the Android "Pair with QR code" screen scans."""
    for label, value in (("name", name), ("password", password)):
        if not value or _FORBIDDEN & set(value):
            raise ValueError(f"invalid pairing {label}")
    return f"WIFI:T:ADB;S:{name};P:{password};;"


def qr_modules(text: str) -> List[List[int]]:
    """Encode text at ECC medium; rows of 0/1 without a quiet zone."""
    code = qrcodegen.QrCode.encode_text(text, qrcodegen.QrCode.Ecc.MEDIUM)
    size = code.get_size()
    return [[1 if code.get_module(x, y) else 0 for x in range(size)] for y in range(size)]


def qr_svg(modules: List[List[int]], scale: int = 8, border: int = 4) -> str:
    """Render modules as a black-on-white SVG, independent of any page theme."""
    size = len(modules)
    total = size + 2 * border
    cells = [
        f"M{x + border} {y + border}h1v1h-1z"
        for y, row in enumerate(modules)
        for x, cell in enumerate(row)
        if cell
    ]
    px = total * scale
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" '
        f'viewBox="0 0 {total} {total}" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#fff"/>'
        f'<path d="{" ".join(cells)}" fill="#000"/></svg>'
    )
