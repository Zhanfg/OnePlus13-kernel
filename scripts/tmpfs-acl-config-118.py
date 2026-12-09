#!/usr/bin/env python3
"""Permit only the TMPFS ACL flag and the XATTR it selects in this lab."""

import argparse
import pathlib
import runpy


common = runpy.run_path(str(pathlib.Path(__file__).with_name("cake-config-118.py")))
parse = common["parse"]
REQUIRED = {**common["REQUIRED_BASE"], "CONFIG_TMPFS": "y", "CONFIG_FS_POSIX_ACL": "y"}
ACL = "CONFIG_TMPFS_POSIX_ACL"
XATTR = "CONFIG_TMPFS_XATTR"


def overlay(text):
    settings = parse(text)
    anchor = "CONFIG_TMPFS=y\n"
    if settings.get("CONFIG_TMPFS") != "y" or text.count(anchor) != 1:
        raise ValueError("expected exact stock TMPFS anchor")
    if ACL in settings or XATTR in settings:
        raise ValueError("expected canonical source defconfig without explicit ACL/XATTR")
    return text.replace(anchor, anchor + f"{ACL}=y\n", 1)


def verify(stock, candidate):
    baseline, configured = parse(stock), parse(candidate)
    for name, expected in REQUIRED.items():
        if baseline.get(name) != expected:
            raise ValueError(f"expected stock {name}={expected}")
    for name in (ACL, XATTR):
        if baseline.pop(name, "n") != "n" or configured.pop(name, None) != "y":
            raise ValueError(f"expected {name} off in stock and built-in in candidate")
    if baseline != configured:
        changed = sorted(k for k in baseline.keys() | configured.keys()
                         if baseline.get(k) != configured.get(k))
        raise ValueError("unexpected change: " + ", ".join(changed))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("overlay").add_argument("file", type=pathlib.Path)
    check = sub.add_parser("verify")
    check.add_argument("stock", type=pathlib.Path)
    check.add_argument("candidate", type=pathlib.Path)
    args = p.parse_args()
    try:
        if args.command == "overlay":
            args.file.write_text(overlay(args.file.read_text(encoding="utf-8")), encoding="utf-8")
        else:
            verify(args.stock.read_text(encoding="utf-8"), args.candidate.read_text(encoding="utf-8"))
            print("Only TMPFS POSIX ACL and selected XATTR differ")
    except (OSError, ValueError) as exc:
        p.exit(1, f"TMPFS ACL scope rejected: {exc}\n")


if __name__ == "__main__":
    main()
