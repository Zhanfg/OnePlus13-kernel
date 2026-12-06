#!/usr/bin/env python3
"""Compare saved kmod module import CRCs with a candidate export table."""

import argparse
import importlib.util
import json
import sys
from pathlib import Path


MODULE = importlib.util.spec_from_file_location(
    "fusion_symbol_compare", Path(__file__).with_name("compare-kmi-symbols.py")
)
COMPARE = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(COMPARE)


def parse_imports(data):
    imports = {}
    for n, line in enumerate(data.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        fields = line.split()
        if (
            len(fields) != 2 or not COMPARE.CRC.fullmatch(fields[0])
            or not COMPARE.SYMBOL.fullmatch(fields[1])
        ):
            raise ValueError(f"line {n}: expected a CRC and an import symbol")
        crc, symbol = fields
        if symbol in imports:
            raise ValueError(f"line {n}: duplicate imported symbol")
        imports[symbol] = crc.lower()
    if not imports:
        raise ValueError("no module import records")
    return imports


def audit(imports, exports):
    differences = []
    for symbol, expected in sorted(imports.items()):
        entry = exports.get(symbol)
        actual = entry["crc"] if entry else None
        if actual is None:
            problem = "not_in_candidate_export_table"
        elif "0x00000000" in (actual, expected):
            problem = "unverified_crc"
        elif actual != expected:
            problem = "crc_changed"
        else:
            continue
        differences.append({
            "symbol": symbol, "problem": problem, "expected_crc": expected, "candidate_crc": actual,
        })
    return differences


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--imports", type=Path, nargs="+", required=True,
                   help="saved modprobe --show-modversions output, one file per module")
    args = p.parse_args()
    try:
        exports, export_hash = COMPARE.read_input(args.candidate, "candidate", COMPARE.parse_symvers)
        seen = set()
        modules = []
        for path in args.imports:
            if path.name in seen:
                raise ValueError("import filenames must uniquely identify each module")
            seen.add(path.name)
            imports, digest = COMPARE.read_input(path, path.name, parse_imports)
            modules.append({
                "name": path.name, "sha256": digest, "imports": len(imports),
                "differences": audit(imports, exports),
            })
    except ValueError as e:
        print(f"Invalid evidence: {e}", file=sys.stderr)
        return 2
    modules.sort(key=lambda item: item["name"])
    complete = not any(module["differences"] for module in modules)
    print(json.dumps({
        "schema_version": 1, "scope": "input_module_import_crc_vs_supplied_exports_only",
        "candidate_sha256": export_hash, "matched": complete, "kmi_verified": False,
        "modules": modules,
    }, sort_keys=True, indent=2))
    return int(not complete)


if __name__ == "__main__":
    sys.exit(main())
