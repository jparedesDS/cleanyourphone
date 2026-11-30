"""`common`: low-risk catalog apps on any phone, for the "no profile" path.

Read-only. It lists catalog entries (catalog/packages.json) that are installed and enabled on this
phone (preloads and apps the person installed alike: many brands ship preloads as ordinary
removable apps), for its brand or "any", not protected, not a role holder or the keyboard, not on
the matching profile's `never` list, not kept on by bisect and not already changed by this tool.
"""

from __future__ import annotations

import argparse
from typing import Any, Dict, List

try:  # imported as tools.common
    from . import adb, catalog, extra, ui
except ImportError:  # run from tools/
    import adb  # type: ignore
    import catalog  # type: ignore
    import extra  # type: ignore
    import ui  # type: ignore

_RISK_ORDER = {risk: index for index, risk in enumerate(catalog.RISKS)}


def _load_valid_packages() -> Dict[str, Any]:
    try:
        data = catalog.load_packages()
    except ValueError as exc:
        ui.die(str(exc))
    errors = catalog.validate_packages(data)
    if errors:
        ui.die("the package catalog is invalid:\n  " + "\n  ".join(errors))
    return data


def _journal_changed(serial: str) -> set:
    try:
        journal = adb.load_applied(serial)
    except adb.UnknownDeviceError:
        return set()  # nothing recorded for this phone
    return set(journal.get("packages") or {}) | set(journal.get("silenced") or {})


def rows(serial: str, *, include_all: bool) -> Dict[str, Any]:
    """The `common --json` result for one phone. Exits 2 when it cannot be sure."""
    data = _load_valid_packages()
    probe = adb.probe_device(serial)
    sdk = int(probe.get("sdk") or 0)
    refusal = ui.android_refusal(sdk)
    if refusal:
        ui.die(refusal)
    blocked = extra.phone_blocker(serial, probe)
    # Every enabled package, not only `pm list packages -s`: Transsion, OPPO, realme and Xiaomi ship
    # many preloads as ordinary removable apps, so `-s` would hide them.
    enabled = adb.package_set(serial, "-e")
    changed = adb.package_set(serial, "-d") | _journal_changed(serial)
    brand = catalog.brand_key(probe)
    out: List[Dict[str, Any]] = []
    for entry in catalog.packages_for(data, brand, sdk):
        package = entry["package"]
        if entry["risk"] != "low" and not include_all:
            continue
        if package not in enabled or package in changed or blocked(package) is not None:
            continue
        out.append(
            {
                "package": package,
                "name": entry["name"],
                "what": entry["what"],
                "breaks": entry["breaks"],
                "risk": entry["risk"],
                "alternative": entry.get("alternative"),
            }
        )
    out.sort(key=lambda row: (_RISK_ORDER[row["risk"]], row["name"]["en"].lower()))
    return {"brand": brand, "sdk": sdk, "tested_android": sdk >= ui.TESTED_SDK, "rows": out}


def cmd_common(args: argparse.Namespace) -> int:
    serial = adb.pick_serial(args.serial)
    result = rows(serial, include_all=args.all)
    if args.json:
        ui.print_json(result)
        return 0
    lang = args.lang
    es = lang == "es"
    labels = (
        ("Nombre", "Riesgo", "Qué es", "Qué deja de funcionar", "Alternativa")
        if es
        else ("NAME", "RISK", "WHAT IT IS", "WHAT BREAKS", "ALTERNATIVE")
    )
    risks = {"low": "bajo", "care": "con cuidado", "expert": "experto"} if es else {}
    if not result["tested_android"]:
        # Only SDK 23-25 get here: below 23 `rows` refuses.
        print(
            f"{ui.ANDROID_6_7_LABEL_ES}; revisa cada app antes de cambiar nada."
            if es
            else f"{ui.ANDROID_6_7_LABEL}; check each app before changing anything."
        )
    for row in result["rows"]:
        print(f"{labels[0]}: {row['name'][lang]} ({row['package']})")
        print(f"  {labels[1]}: {risks.get(row['risk'], row['risk'])}")
        print(f"  {labels[2]}: {row['what'][lang]}")
        print(f"  {labels[3]}: {row['breaks'][lang]}")
        if row["alternative"]:
            print(f"  {labels[4]}: {row['alternative'][lang]}")
    if not result["rows"]:
        print("No hay apps comunes que ofrecer en este móvil." if es else "No common apps to offer on this phone.")
    return 0


def add_subparsers(sub: argparse._SubParsersAction) -> None:
    common = sub.add_parser("common", help="list low-risk catalog apps on this phone (any brand)")
    common.add_argument("--lang", choices=["en", "es"], default="en")
    common.add_argument("--all", action="store_true", help="also list care and expert entries")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    common.set_defaults(func=cmd_common)
