#!/usr/bin/env python3
"""Compare selected exported symbols in two kbuild Module.symvers files."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


CRC = re.compile(r"0x[0-9a-fA-F]{8}\Z")
SYMBOL = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
EXPORTS = {"EXPORT_SYMBOL", "EXPORT_SYMBOL_GPL"}


def parse_symvers(data):
    result = {}
    for n, line in enumerate(data.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) == 4:
            fields.append("")
        if len(fields) != 5:
            raise ValueError(f"line {n}: expected four or five tab-separated fields")
        crc, symbol, owner, export, namespace = fields
        if (
            not CRC.fullmatch(crc) or not SYMBOL.fullmatch(symbol) or not owner
            or any(c.isspace() for c in owner) or export not in EXPORTS
        ):
            raise ValueError(f"line {n}: invalid export record")
        if symbol in result:
            raise ValueError(f"line {n}: duplicate export")
        result[symbol] = {
            "crc": crc.lower(), "owner": owner, "export": export, "namespace": namespace,
        }
    if not result:
        raise ValueError("no export records")
    return result


def parse_required(data):
    result = set()
    for n, line in enumerate(data.decode("utf-8").splitlines(), 1):
        symbol = line.partition("#")[0].strip()
        if not symbol:
            continue
        if not SYMBOL.fullmatch(symbol) or symbol in result:
            raise ValueError(f"line {n}: invalid or duplicate required symbol")
        result.add(symbol)
    if not result:
        raise ValueError("no required symbols")
    return sorted(result)


def compare(reference, candidate, required):
    report = []
    for name in required:
        before, after = reference.get(name), candidate.get(name)
        if before is None or after is None:
            missing = []
            if before is None:
                missing.append("reference")
            if after is None:
                missing.append("candidate")
            report.append({"symbol": name, "problem": "missing", "inputs": missing})
            continue
        if "0x00000000" in (before["crc"], after["crc"]):
            report.append({"symbol": name, "problem": "unverified_crc"})
            continue
        for field in ("crc", "owner", "export", "namespace"):
            if before[field] != after[field]:
                report.append({
                    "symbol": name, "problem": field + "_changed",
                    "reference": before[field], "candidate": after[field],
                })
    return report


def read_input(path, role, parser):
    try:
        data = path.read_bytes()
        return parser(data), hashlib.sha256(data).hexdigest()
    except (OSError, ValueError) as e:
        raise ValueError(f"{role}: {e}") from e


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--required", type=Path, required=True,
                   help="one required symbol per line; # comments allowed")
    args = p.parse_args()
    try:
        old, old_hash = read_input(args.reference, "reference", parse_symvers)
        new, new_hash = read_input(args.candidate, "candidate", parse_symvers)
        required, required_hash = read_input(args.required, "required", parse_required)
    except ValueError as e:
        print(f"Invalid evidence: {e}", file=sys.stderr)
        return 2
    differences = compare(old, new, required)
    print(json.dumps({
        "schema_version": 1, "scope": "selected_exported_symbol_metadata_only",
        "required_count": len(required), "matched": not differences, "kmi_verified": False,
        "sha256": {"reference": old_hash, "candidate": new_hash, "required": required_hash},
        "differences": differences,
    }, sort_keys=True, indent=2))
    return int(bool(differences))


if __name__ == "__main__":
    sys.exit(main())
