"""Brand-specific hints: one plain next step when a brand's phone refuses changes.

`HINTS` maps a code to {lang: (message, next)}. The CLI prints English; the app and the skill use
the Spanish text through their own language switch.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

try:  # imported as tools.brand_text
    from . import adb, catalog
except ImportError:  # run from tools/
    import adb  # type: ignore
    import catalog  # type: ignore

HINTS: Dict[str, Dict[str, Tuple[str, str]]] = {
    "xiaomi_security_settings": {
        "en": (
            "Xiaomi, Redmi and POCO phones refuse changes from the computer until a second switch is on.",
            "On the phone open Settings, Developer options, turn on USB debugging (Security settings), "
            "accept the prompt, then run the command again.",
        ),
        "es": (
            "Los teléfonos Xiaomi, Redmi y POCO rechazan cambios desde el ordenador hasta activar un segundo interruptor.",
            "En el teléfono abre Ajustes, Opciones para desarrolladores, activa Depuración USB (ajustes de seguridad), "
            "acepta el aviso y vuelve a ejecutar el comando.",
        ),
    },
    "oplus_permission_monitoring": {
        "en": (
            "Oppo, Realme and OnePlus phones can refuse changes while permission monitoring is on.",
            "On the phone open Settings, Developer options, turn on Disable permission monitoring, "
            "then run the command again.",
        ),
        "es": (
            "Los teléfonos Oppo, Realme y OnePlus pueden rechazar cambios mientras la supervisión de permisos está activa.",
            "En el teléfono abre Ajustes, Opciones para desarrolladores, activa Desactivar la supervisión de permisos "
            "y vuelve a ejecutar el comando.",
        ),
    },
}

# One shell call that prints, one per line: brand, manufacturer, the Xiaomi security-settings prop.
PROPS_COMMAND = "getprop ro.product.brand; getprop ro.product.manufacturer; getprop persist.security.adbinput"
XIAOMI_PROP = "persist.security.adbinput"


def parse_props(text: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Turn the output of PROPS_COMMAND into (probe-like brand fields, props)."""
    lines = (text or "").splitlines()
    lines += [""] * (3 - len(lines))
    brand, manufacturer, adbinput = (line.strip() for line in lines[:3])
    return {"brand": brand, "manufacturer": manufacturer}, {XIAOMI_PROP: adbinput}


def _entry(code: str, lang: str = "en") -> Dict[str, str]:
    message, next_step = HINTS[code][lang]
    return {"code": code, "message": message, "next": next_step}


def brand_hints(probe: Dict[str, Any], props: Dict[str, str]) -> List[Dict[str, str]]:
    """Hints that apply to this phone before any refusal (English)."""
    if catalog.brand_key(probe) == "xiaomi" and props.get(XIAOMI_PROP) != "1":
        return [_entry("xiaomi_security_settings")]
    return []


def refusal_hint_for(serial: str, output: str) -> str:
    """` <hint>` to append to a refusal message when `output` is a SecurityException, else ''."""
    if "SecurityException" not in output:
        return ""
    try:
        fields = {"brand": adb.getprop(serial, "ro.product.brand"),
                  "manufacturer": adb.getprop(serial, "ro.product.manufacturer")}
    except Exception:
        return ""
    line = refusal_hint(catalog.brand_key(fields))
    return f" {line}" if line else ""


def refusal_hint(brand: str) -> Optional[str]:
    """One English line to append to a SecurityException refusal on this brand, or None."""
    code = {"xiaomi": "xiaomi_security_settings", "oplus": "oplus_permission_monitoring"}.get(brand)
    if not code:
        return None
    message, next_step = HINTS[code]["en"]
    return f"{message} {next_step}"
