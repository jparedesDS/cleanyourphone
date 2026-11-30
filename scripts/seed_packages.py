#!/usr/bin/env python3
"""List profile packages as a starting point for `catalog/packages.json`.

Maintainer helper only; not used at runtime. It prints every package found in a profile's `ask` or
`disable` list with the profiles that mention it, their verification level and the first `why` and
`breaks` text. That text is a hint for the maintainer: catalog entries are written by hand, and a
`documented` profile only proves that a package exists, not that it is safe to turn off.

    python scripts/seed_packages.py                 # table, most common packages first
    python scripts/seed_packages.py --json          # machine-readable
    python scripts/seed_packages.py --missing       # only packages not yet in packages.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROFILES = ROOT / "profiles"
CATALOG = ROOT / "catalog" / "packages.json"


def collect(profile_dir: Path = PROFILES) -> dict:
    seen: dict = defaultdict(lambda: {"profiles": [], "device": [], "never_in": [], "why": "", "breaks": ""})
    for path in sorted(profile_dir.rglob("*.json")):
        if path.name == "schema.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        rel = path.relative_to(ROOT).as_posix()
        for item in data.get("never", []):
            if isinstance(item, dict) and item.get("package"):
                seen[item["package"]]["never_in"].append(rel)
        for field in ("disable", "ask"):
            for item in data.get(field, []):
                if not isinstance(item, dict) or not item.get("package"):
                    continue
                row = seen[item["package"]]
                row["profiles"].append(rel)
                if data.get("verification") == "device":
                    row["device"].append(rel)
                if not row["why"]:
                    row["why"] = item.get("why", "")
                    row["breaks"] = item.get("breaks", "")
    return {k: v for k, v in seen.items() if v["profiles"]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("--missing", action="store_true", help="skip packages already in packages.json")
    args = parser.parse_args(argv)

    rows = collect()
    if args.missing and CATALOG.is_file():
        have = {e["package"] for e in json.loads(CATALOG.read_text(encoding="utf-8")).get("entries", [])}
        rows = {k: v for k, v in rows.items() if k not in have}
    ordered = sorted(rows.items(), key=lambda kv: (-len(kv[1]["profiles"]), kv[0]))
    if args.json:
        json.dump(dict(ordered), sys.stdout, indent=2, ensure_ascii=False)
        print()
        return 0
    for package, row in ordered:
        flags = []
        if row["device"]:
            flags.append("device")
        if row["never_in"]:
            flags.append("NEVER")
        print(f"{len(row['profiles']):4d}  {package}  [{','.join(flags)}]  {row['why']} / {row['breaks']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
