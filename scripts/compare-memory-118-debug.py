#!/usr/bin/env python3
"""Read-only common Debug evidence check. Not an OEM or runtime gate."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HEX40 = re.compile(r"[a-f0-9]{40}")
HEX64 = re.compile(r"[a-f0-9]{64}")
EXPECTED_DELTA = {
    "CONFIG_ZRAM_DEF_COMP_LZORLE": ("y", "n"),
    "CONFIG_ZRAM_DEF_COMP_LZ4": ("n", "y"),
    "CONFIG_ZRAM_DEF_COMP": ('"lzo-rle"', '"lz4"'),
}
REQUIRED = {
    "CONFIG_ARM64_4K_PAGES": "y", "CONFIG_ZRAM": "m", "CONFIG_ZSMALLOC": "m",
    "CONFIG_MODVERSIONS": "y", "CONFIG_MODULE_SIG": "y",
    "CONFIG_MODULE_SIG_PROTECT": "y", "CONFIG_HARDENED_USERCOPY": "y",
    "CONFIG_SECURITY_SELINUX": "y",
}


def bounded(path, limit=16 * 1024 * 1024):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError(f"empty or oversized: {path.name}")
    return data


def token(data, pattern, label):
    value = data.decode().strip()
    if not pattern.fullmatch(value):
        raise ValueError(f"bad {label}")
    return value


def config(data):
    values = {}
    for line in data.decode().splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            key, value = line.split("=", 1)
        elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
            key, value = line.split()[1], "n"
        else:
            continue
        if key in values:
            raise ValueError(f"duplicate config key: {key}")
        values[key] = value
    return values


def compilers(data):
    hashes = {}
    for row in data.decode().splitlines():
        digest, filename = row.split(maxsplit=1)
        name = Path(filename.lstrip("*")).name
        if name in hashes or not HEX64.fullmatch(digest):
            raise ValueError("bad compiler digest entry")
        hashes[name] = digest
    if set(hashes) != {"clang", "ld.lld"}:
        raise ValueError("compiler and linker digest required")
    return hashes


def inspect(root, profile):
    def read(name):
        return bounded(root / name)
    if read("mode.txt").decode().strip() != "debug":
        raise ValueError("expected common debug evidence")
    if read("profile.txt").decode().strip() != profile:
        raise ValueError(f"expected profile {profile}")
    if read("exit.tsv").decode().strip().split("\t")[:2] != ["complete", "0"]:
        raise ValueError("incomplete build")
    embedded = config(read("image.config"))
    if embedded != config(read("final.config")):
        raise ValueError("final and embedded configurations differ")
    return {
        "config": embedded,
        "control": token(read("control.sha"), HEX40, "control SHA"),
        "source": token(read("common.sha"), HEX40, "source SHA"),
        "compilers": compilers(read("compiler.sha256")),
        "exports": read("Module.symvers"),
        "modules_order": read("modules.order"),
        "modules_builtin": read("modules.builtin"),
    }


def compare(before, after):
    old, new = inspect(before, "stock"), inspect(after, "memory-lz4")
    a, b = old["config"], new["config"]
    delta = {key: (a.get(key), b.get(key)) for key in sorted(a.keys() | b.keys())
             if a.get(key) != b.get(key)}
    checks = {
        "same_source": old["source"] == new["source"],
        "same_compilers": old["compilers"] == new["compilers"],
        "only_expected_config_delta": delta == EXPECTED_DELTA,
        "required_config_kept": all(a.get(k) == b.get(k) == v for k, v in REQUIRED.items()),
        **{key + "_equal": old[key] == new[key]
           for key in ("exports", "modules_order", "modules_builtin")},
    }
    return {
        "scope": "isolated common Debug evidence only",
        "result": "expected" if all(checks.values()) else "differs",
        "checks": checks,
        "config_delta": delta,
        "control_sha": [old["control"], new["control"]],
        "same_control": old["control"] == new["control"],
        "source_sha": [old["source"], new["source"]],
        "export_rows": [len(side["exports"].splitlines()) for side in (old, new)],
        "export_table_sha256": [hashlib.sha256(side["exports"]).hexdigest() for side in (old, new)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("memory_lz4", type=Path)
    args = parser.parse_args()
    try:
        result = compare(args.stock, args.memory_lz4)
    except (OSError, ValueError) as error:
        print(f"Invalid evidence: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["result"] == "expected" else 1


if __name__ == "__main__":
    sys.exit(main())
