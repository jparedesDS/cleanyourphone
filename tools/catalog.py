"""The ads and spam catalog: loading, validation and filtering for one phone.

`catalog/ads.json` lists preinstalled apps that show ads, recommendations or notification spam, and
each brand's own switches to turn ads off. Every text is written for this project (MIT); every entry
names at least one source. Nothing here talks to a phone: callers pass the enabled packages and a
`blocked(pkg)` function (protected list, role holders, profile `never`).
"""

from __future__ import annotations

import json
import os
import site
import sys
import sysconfig
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

try:  # imported as cleanyourphone.catalog
    from . import adb, protected
except ImportError:  # run from tools/
    import adb  # type: ignore
    import protected  # type: ignore

ROOT = Path(__file__).resolve().parent.parent

SCHEMA = 1
LANGS = ("en", "es")
KINDS = ("ads", "recommendations", "notification_spam", "store", "preload_stub")
DEFAULTS = ("disable", "silence")
SCREENS = ("app", "notifications")
BRANDS = ("xiaomi", "samsung", "oplus", "motorola", "transsion", "huawei", "vivo", "google", "other")

# brand/manufacturer value (lower case) -> catalog brand key
_BRAND_ALIASES = {
    "xiaomi": "xiaomi",
    "redmi": "xiaomi",
    "poco": "xiaomi",
    "samsung": "samsung",
    "oppo": "oplus",
    "realme": "oplus",
    "oneplus": "oplus",
    "motorola": "motorola",
    "tecno": "transsion",
    "infinix": "transsion",
    "itel": "transsion",
    "huawei": "huawei",
    "honor": "huawei",
    "vivo": "vivo",
    "google": "google",
}


def _catalog_dir() -> Path:
    """Find the catalog in a source checkout, a wheel install, or an explicit override."""
    override = os.environ.get("CLEANYOURPHONE_CATALOG")
    if override:
        return Path(override).expanduser()
    source = ROOT / "catalog"
    if (source / "ads.json").is_file():
        return source
    candidates = []
    data = sysconfig.get_path("data")
    if data:
        candidates.append(Path(data) / "share" / "cleanyourphone" / "catalog")
    candidates.append(Path(sys.prefix) / "share" / "cleanyourphone" / "catalog")
    try:
        userbase = site.getuserbase()
    except Exception:  # some embedded interpreters have no user base
        userbase = None
    if userbase:
        candidates.append(Path(userbase) / "share" / "cleanyourphone" / "catalog")
    candidates.append(Path.home() / ".cleanyourphone" / "catalog")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return source


CATALOG_DIR = _catalog_dir()


def load_ads(path: Optional[Path] = None) -> Dict[str, Any]:
    """Read `ads.json`. A malformed file raises ValueError naming the file."""
    path = Path(path) if path is not None else CATALOG_DIR / "ads.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: cannot read the ads catalog: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path}: the ads catalog must be a JSON object")
    return data


def _check_text(value: Any, where: str, field: str, errors: List[str]) -> None:
    if not isinstance(value, dict):
        errors.append(f"{where}: {field} must be an object with {', '.join(LANGS)}")
        return
    for lang in LANGS:
        text = value.get(lang)
        if not isinstance(text, str) or not text.strip():
            errors.append(f"{where}: {field} is missing '{lang}'")


def _check_steps(value: Any, where: str, errors: List[str]) -> None:
    if not isinstance(value, dict):
        errors.append(f"{where}: steps must be an object with {', '.join(LANGS)}")
        return
    counts = set()
    for lang in LANGS:
        steps = value.get(lang)
        if not isinstance(steps, list) or not steps or not all(
            isinstance(s, str) and s.strip() for s in steps
        ):
            errors.append(f"{where}: steps is missing '{lang}' or has an empty step")
            continue
        counts.add(len(steps))
    if len(counts) > 1:
        errors.append(f"{where}: steps differ in number between languages")


def validate_ads(data: Dict[str, Any]) -> List[str]:
    """Return a list of problems with the catalog; an empty list means it is valid."""
    errors: List[str] = []
    if not isinstance(data, dict):
        return ["catalog must be a JSON object"]
    if data.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA}")
    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("entries must be a non-empty list")
        entries = []
    seen: Set[str] = set()
    for index, entry in enumerate(entries):
        where = f"entries[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{where}: must be an object")
            continue
        package = entry.get("package")
        if not isinstance(package, str) or not adb.valid_package(package):
            errors.append(f"{where}: invalid package name {package!r}")
        else:
            where = f"{where} ({package})"
            if package in seen:
                errors.append(f"{where}: duplicate package")
            seen.add(package)
            why = protected.reason(package)
            if why is not None:
                errors.append(f"{where}: protected package ({why})")
        brands = entry.get("brands")
        if not isinstance(brands, list) or not brands:
            errors.append(f"{where}: brands must be a non-empty list")
        else:
            for brand in brands:
                if brand != "any" and brand not in BRANDS:
                    errors.append(f"{where}: unknown brand {brand!r}")
        if entry.get("kind") not in KINDS:
            errors.append(f"{where}: unknown kind {entry.get('kind')!r}")
        fallback = entry.get("silence_unless_enabled")
        if fallback is not None and not (isinstance(fallback, str) and adb.valid_package(fallback)):
            errors.append(f"{where}: silence_unless_enabled must be a package name, got {fallback!r}")
        if entry.get("default") not in DEFAULTS:
            errors.append(f"{where}: unknown default {entry.get('default')!r}")
        for field in ("name", "what", "breaks"):
            _check_text(entry.get(field), where, field, errors)
        sources = entry.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{where}: needs at least one source")
        else:
            for source in sources:
                ok = isinstance(source, str) and (
                    source.startswith("https://")
                    or (source.startswith("profiles/") and source.endswith(".json"))
                )
                if not ok:
                    errors.append(f"{where}: source must be a profiles/...json path or https URL: {source!r}")
    guides = data.get("guides", [])
    if not isinstance(guides, list):
        errors.append("guides must be a list")
        guides = []
    for index, guide in enumerate(guides):
        where = f"guides[{index}]"
        if not isinstance(guide, dict):
            errors.append(f"{where}: must be an object")
            continue
        if guide.get("brand") == "any":
            # `guides_for` shows a guide only on its own brand; "any" would never be shown.
            errors.append(f"{where}: brand 'any' is not allowed for a guide; name one brand")
        elif guide.get("brand") not in BRANDS:
            errors.append(f"{where}: unknown brand {guide.get('brand')!r}")
        _check_text(guide.get("title"), where, "title", errors)
        _check_steps(guide.get("steps"), where, errors)
        opens = guide.get("open", [])
        if not isinstance(opens, list):
            errors.append(f"{where}: open must be a list")
            continue
        for item in opens:
            if not isinstance(item, dict):
                errors.append(f"{where}: open item must be an object")
                continue
            if item.get("package") not in seen:
                errors.append(f"{where}: open package {item.get('package')!r} not in entries")
            if item.get("screen") not in SCREENS:
                errors.append(f"{where}: open screen must be one of {', '.join(SCREENS)}")
        sources = guide.get("sources", [])
        if not isinstance(sources, list):
            errors.append(f"{where}: sources must be a list")
    return errors


def brand_key(probe: Dict[str, Any]) -> str:
    """Map a probe's brand/manufacturer to a catalog brand key, or "other"."""
    for field in ("brand", "manufacturer"):
        value = str(probe.get(field) or "").strip().lower()
        if value in _BRAND_ALIASES:
            return _BRAND_ALIASES[value]
    return "other"


def _pick(text: Any, lang: str) -> str:
    if isinstance(text, dict):
        return text.get(lang) or text.get("en") or ""
    return str(text or "")


def _action(entry: Dict[str, Any], enabled: Set[str]) -> str:
    fallback = entry.get("silence_unless_enabled")
    if fallback and fallback not in enabled:
        return "silence"
    return entry["default"]


def ads_rows(
    data: Dict[str, Any],
    enabled: Set[str],
    brand: str,
    lang: str,
    blocked: Callable[[str], Optional[str]],
) -> List[Dict[str, str]]:
    """Catalog rows for this phone: enabled, for this brand (or "any"), and not blocked.

    `data` must have passed `validate_ads` first; this function trusts its shape. A row's action is
    the entry's `default`, except that an entry with `silence_unless_enabled: <pkg>` is only offered
    for silencing when <pkg> is not enabled (e.g. a brand store on a phone without Google Play).
    """
    rows = []
    for entry in data.get("entries", []):
        package = entry["package"]
        if package not in enabled:
            continue
        brands = entry.get("brands", [])
        if brand not in brands and "any" not in brands:
            continue
        if blocked(package) is not None:
            continue
        rows.append(
            {
                "package": package,
                "kind": entry["kind"],
                "action": _action(entry, enabled),
                "name": _pick(entry["name"], lang),
                "what": _pick(entry["what"], lang),
                "breaks": _pick(entry["breaks"], lang),
            }
        )
    order = {kind: index for index, kind in enumerate(KINDS)}
    rows.sort(key=lambda r: (order.get(r["kind"], len(KINDS)), r["name"].casefold(), r["package"]))
    return rows


def guides_for(data: Dict[str, Any], brand: str, lang: str) -> List[Dict[str, Any]]:
    """The in-phone guides for this brand, in `lang` (English when missing)."""
    out = []
    for guide in data.get("guides", []):
        if guide.get("brand") != brand:
            continue
        steps = guide.get("steps", {})
        out.append(
            {
                "brand": guide["brand"],
                "title": _pick(guide.get("title"), lang),
                "steps": list(steps.get(lang) or steps.get("en") or []),
                "open": [dict(item) for item in guide.get("open", [])],
            }
        )
    return out
