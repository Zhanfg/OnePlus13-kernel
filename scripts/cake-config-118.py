#!/usr/bin/env python3
"""Restrict the Charon CAKE experiment to a single optional module."""

import argparse
import pathlib
import re


OPTION = "CONFIG_NET_SCH_CAKE"
REQUIRED_BASE = {
    "CONFIG_NET_SCHED": "y",
    "CONFIG_MODULES": "y",
    "CONFIG_MODULE_SIG": "y",
    "CONFIG_MODULE_SIG_ALL": "y",
    "CONFIG_MODULE_SIG_PROTECT": "y",
    "CONFIG_MODVERSIONS": "y",
    "CONFIG_ARM64_4K_PAGES": "y",
    "CONFIG_SECURITY_SELINUX": "y",
    "CONFIG_HARDENED_USERCOPY": "y",
}


def parse(text):
    out = {}
    for line in text.splitlines():
        item = re.fullmatch(r"(CONFIG_[A-Za-z0-9_]+)=(.+)", line)
        disabled = re.fullmatch(r"# (CONFIG_[A-Za-z0-9_]+) is not set", line)
        if item:
            name, value = item.groups()
        elif disabled:
            name, value = disabled.group(1), "n"
        else:
            if line.startswith("CONFIG_"):
                raise ValueError(f"malformed configuration declaration: {line}")
            continue
        if name in out:
            raise ValueError(f"duplicate option: {name}")
        out[name] = value
    return out


def overlay(text):
    options = parse(text)
    if options.get("CONFIG_NET_SCHED") != "y" or options.get(OPTION, "n") != "n":
        raise ValueError("expected stock scheduler support and CAKE off")
    if OPTION in options:
        for declaration in (f"# {OPTION} is not set\n", f"{OPTION}=n\n"):
            if text.count(declaration) == 1:
                return text.replace(declaration, f"{OPTION}=m\n", 1)
        raise ValueError("cannot replace the existing CAKE declaration exactly")
    anchor = "CONFIG_NET_SCH_FQ=y\n"
    if text.count(anchor) != 1:
        raise ValueError("unexpected FQ config anchor")
    return text.replace(anchor, f"{OPTION}=m\n" + anchor, 1)


def verify(baseline, candidate):
    before, after = parse(baseline), parse(candidate)
    for opt, expected in REQUIRED_BASE.items():
        if before.get(opt) != expected:
            raise ValueError(f"required baseline option {opt}={expected} missing")
    if before.pop(OPTION, "n") != "n" or after.pop(OPTION, None) != "m":
        raise ValueError("CAKE must be absent/disabled before and modular after")
    if before != after:
        changed = sorted(key for key in before.keys() | after.keys()
                         if before.get(key) != after.get(key))
        raise ValueError("unexpected config difference: " + ", ".join(changed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    edit = sub.add_parser("overlay")
    edit.add_argument("path", type=pathlib.Path)
    check = sub.add_parser("verify")
    check.add_argument("baseline", type=pathlib.Path)
    check.add_argument("candidate", type=pathlib.Path)
    args = parser.parse_args()
    try:
        if args.command == "overlay":
            args.path.write_text(overlay(args.path.read_text(encoding="utf-8")), encoding="utf-8")
        else:
            verify(args.baseline.read_text(encoding="utf-8"), args.candidate.read_text(encoding="utf-8"))
            print("Same normalized configuration except CONFIG_NET_SCH_CAKE=n -> m")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"CAKE scope check failed: {exc}\n")


if __name__ == "__main__":
    main()
