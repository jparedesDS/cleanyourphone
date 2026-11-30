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
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

try:  # imported as cleanyourphone.catalog
    from . import adb, profiles, protected
except ImportError:  # run from tools/
    import adb  # type: ignore
    import profiles  # type: ignore
    import protected  # type: ignore

ROOT = Path(__file__).resolve().parent.parent

SCHEMA = 1
LANGS = ("en", "es")
KINDS = ("ads", "recommendations", "notification_spam", "store", "preload_stub")
DEFAULTS = ("disable", "silence")
SCREENS = ("app", "notifications")
RISKS = ("low", "care", "expert")
NOT_A_NAME = "Protected by CleanYourPhone"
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

# Stock dialers, SMS apps, launchers and keyboards. A phone can hand one of these a role, so none
# may be a catalog entry at any risk (the role checks in `apply` are a second line of defence).
ROLE_CAPABLE = frozenset(
    {
        # Dialers and contacts: AOSP Dialer, Google Phone, Samsung Phone, Huawei, Oppo, Motorola.
        "com.android.dialer",
        "com.google.android.dialer",
        "com.samsung.android.dialer",
        "com.android.contacts",
        "com.google.android.contacts",
        "com.samsung.android.app.contacts",
        "com.huawei.contacts",
        "com.oppo.dialer",
        "com.motorola.dialer",
        # SMS apps: AOSP Messaging, Google Messages, Samsung Messages, Xiaomi, Huawei, Motorola.
        "com.android.messaging",
        "com.android.mms",
        "com.google.android.apps.messaging",
        "com.samsung.android.messaging",
        "com.miui.mms",
        "com.huawei.message",
        "com.motorola.messaging",
        # Launchers (Home): AOSP Launcher3, Pixel Launcher, One UI Home, MIUI, Moto, Transsion, Huawei.
        "com.android.launcher",
        "com.android.launcher3",
        "com.google.android.apps.nexuslauncher",
        "com.sec.android.app.launcher",
        "com.miui.home",
        "com.mi.android.globallauncher",
        "com.motorola.launcher3",
        "com.transsion.XOSLauncher",
        "com.transsion.hilauncher",
        "com.huawei.android.launcher",
        "com.oppo.launcher",
        "com.android.launcher.oppo",
        "net.oneplus.launcher",
        "com.bbk.launcher2",
        # Keyboards: AOSP LatinIME, Gboard, Samsung Keyboard, Motorola.
        "com.android.inputmethod.latin",
        "com.google.android.inputmethod.latin",
        "com.samsung.android.honeyboard",
        "com.motorola.inputmethod",
    }
)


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


# ---------------------------------------------------------------------------------------------
# Package catalog (`catalog/packages.json`): cross-device entries with a risk word.
# ---------------------------------------------------------------------------------------------


def load_packages(path: Optional[Path] = None) -> Dict[str, Any]:
    """Read `packages.json`. A malformed file raises ValueError naming the file."""
    path = Path(path) if path is not None else _catalog_dir() / "packages.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: cannot read the package catalog: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path}: the package catalog must be a JSON object")
    return data


def _package_list(value: Any, where: str, field: str, errors: List[str]) -> None:
    if not isinstance(value, list):
        errors.append(f"{where}: {field} must be a list of package names")
        return
    for item in value:
        if not (isinstance(item, str) and adb.valid_package(item)):
            errors.append(f"{where}: {field} has an invalid package name {item!r}")


def _profile_source_exists(source: str) -> bool:
    """A `profiles/<brand>/<id>.json` source exists in a checkout or an installed CLI.

    A source checkout keeps the brand folders. An installed CLI ships every profile flat in
    `share/cleanyourphone/profiles`, so the brand folder is not part of the installed path.
    """
    relative = source[len("profiles/"):]
    return (profiles.PROFILES_DIR / relative).is_file() or (
        profiles.PROFILES_DIR / Path(relative).name
    ).is_file()


def validate_packages(
    data: Any,
    *,
    ads: Optional[Dict[str, Any]] = None,
    profile_list: Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    """Return the problems in a package catalog; an empty list means it is valid.

    `ads` and `profile_list` default to the shipped `ads.json` and profiles.
    """
    if not isinstance(data, dict):
        return ["package catalog must be a JSON object"]
    if ads is None:
        ads = load_ads()
    if profile_list is None:
        profile_list = profiles.load_profiles(strict=True)
    ads_names = {
        e.get("package"): e.get("name") for e in ads.get("entries", []) if isinstance(e, dict)
    }
    ads_packages = set(ads_names)
    never: Set[str] = set()
    for profile in profile_list:
        never |= profiles.never_packages(profile)

    errors: List[str] = []
    if data.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA}")
    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("entries must be a non-empty list")
        entries = []
    depended: Set[str] = set()
    for item in entries:
        if isinstance(item, dict) and isinstance(item.get("depends_on"), list):
            depended |= {d for d in item["depends_on"] if isinstance(d, str)}

    seen: Set[str] = set()
    for index, item in enumerate(entries):
        where = f"entries[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: must be an object")
            continue
        package = item.get("package")
        risk = item.get("risk")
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
            if package in ROLE_CAPABLE:
                errors.append(f"{where}: role-capable package (dialer, SMS, launcher or keyboard)")
            if risk == "low":
                if package in never:
                    errors.append(f"{where}: risk low, but a profile lists it under never")
                if package in depended:
                    errors.append(f"{where}: risk low, but another entry depends on it")
            if package in ads_packages and risk != "low":
                errors.append(f"{where}: also in ads.json, so it must be risk low here")
            if package in ads_packages and ads_names[package] is not None and item.get("name") != ads_names[package]:
                errors.append(f"{where}: name differs from ads.json (the ads.json name wins; copy it here)")
        if risk not in RISKS:
            errors.append(f"{where}: unknown risk {risk!r}")
        brands = item.get("brands")
        if not isinstance(brands, list) or not brands:
            errors.append(f"{where}: brands must be a non-empty list")
        else:
            for brand in brands:
                if brand != "any" and brand not in BRANDS:
                    errors.append(f"{where}: unknown brand {brand!r}")
        for field in ("name", "what", "breaks"):
            _check_text(item.get(field), where, field, errors)
        if item.get("alternative") is not None:
            _check_text(item.get("alternative"), where, "alternative", errors)
        for field in ("depends_on", "needed_by"):
            _package_list(item.get(field, []), where, field, errors)
        min_sdk = item.get("min_sdk")
        if min_sdk is not None and (isinstance(min_sdk, bool) or not isinstance(min_sdk, int) or min_sdk < 1):
            errors.append(f"{where}: min_sdk must be a positive integer or null")
        sources = item.get("sources")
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
                elif source.startswith("profiles/") and not _profile_source_exists(source):
                    errors.append(f"{where}: source file does not exist: {source}")
    return errors


def packages_for(data: Dict[str, Any], brand: str, sdk: int) -> List[Dict[str, Any]]:
    """Entries for this phone: its brand key or "any", and `min_sdk` not above `sdk`."""
    out = []
    for item in data.get("entries", []):
        brands = item.get("brands", [])
        if brand not in brands and "any" not in brands:
            continue
        if (item.get("min_sdk") or 0) > sdk:
            continue
        out.append(item)
    return out


_NAME_CACHE: Dict[Tuple[str, str], Dict[str, str]] = {}


def clear_name_cache() -> None:
    _NAME_CACHE.clear()


def _catalog_names(lang: str) -> Dict[str, str]:
    table = _NAME_CACHE.get(("catalog", lang))
    if table is None:
        table = {}
        # packages.json first, then ads.json overwrites it: the ads name wins for display.
        for loader in (load_packages, load_ads):
            try:
                entries = loader().get("entries", [])
            except ValueError:
                continue
            for item in entries:
                if isinstance(item, dict) and item.get("package"):
                    text = _pick(item.get("name"), lang)
                    if text:
                        table[str(item["package"])] = text
        _NAME_CACHE[("catalog", lang)] = table
    return table


def _profile_names(probe: Optional[Dict[str, Any]]) -> Dict[str, str]:
    key = ("profiles", json.dumps(probe or {}, sort_keys=True, default=str))
    table = _NAME_CACHE.get(key)
    if table is None:
        table = {}
        try:
            loaded = profiles.load_profiles()
        except (OSError, ValueError):
            loaded = []
        # Profiles of other phones first, so the matching profile's words win.
        if probe:
            loaded.sort(key=lambda p: profiles.profile_matches(p, probe))
        for profile in loaded:
            for section in ("disable", "ask", "never"):
                for item in profile.get(section, []) or []:
                    if not isinstance(item, dict) or not item.get("package"):
                        continue
                    text = str(item.get("name") or str(item.get("why", "")).split(":")[0]).strip()
                    if text and not text.startswith(NOT_A_NAME):
                        table[str(item["package"])] = text
        _NAME_CACHE[key] = table
    return table


def name_for(package: str, lang: str = "en", probe: Optional[Dict[str, Any]] = None) -> str:
    """A plain name: ads.json, then packages.json, then a profile `name`, else the package id.

    Cached per process. `probe` only changes which profile's words win. A label that says the app
    is protected is never used as a name.
    """
    text = _catalog_names(lang).get(package)
    if text:
        return text
    return _profile_names(probe).get(package, package)


def entry_name(package: str) -> Optional[Dict[str, str]]:
    """`{"en", "es"}` for a package with an ads.json or packages.json entry, else None."""
    en, es = _catalog_names("en").get(package), _catalog_names("es").get(package)
    if not en:
        return None
    return {"en": en, "es": es or en}
