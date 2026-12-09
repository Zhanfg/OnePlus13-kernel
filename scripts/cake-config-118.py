#!/usr/bin/env python3
"""Restrict each Charon qdisc experiment to its one optional module."""

import argparse
import pathlib
import re


QUEUES = {
    "cake": ("CONFIG_NET_SCH_CAKE", "CONFIG_NET_SCH_FQ=y\n"),
    "pie": ("CONFIG_NET_SCH_PIE", "CONFIG_NET_SCH_INGRESS=y\n"),
}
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


def overlay(text, queue="cake"):
    option, anchor = QUEUES[queue]
    options = parse(text)
    if options.get("CONFIG_NET_SCHED") != "y" or options.get(option, "n") != "n":
        raise ValueError(f"expected stock scheduler support and {queue} off")
    if option in options:
        for declaration in (f"# {option} is not set\n", f"{option}=n\n"):
            if text.count(declaration) == 1:
                return text.replace(declaration, f"{option}=m\n", 1)
        raise ValueError(f"cannot replace the existing {queue} declaration exactly")
    if text.count(anchor) != 1:
        raise ValueError(f"unexpected {queue} config anchor")
    return text.replace(anchor, f"{option}=m\n" + anchor, 1)


def verify(baseline, candidate, queue="cake"):
    option, _ = QUEUES[queue]
    before, after = parse(baseline), parse(candidate)
    for opt, expected in REQUIRED_BASE.items():
        if before.get(opt) != expected:
            raise ValueError(f"required baseline option {opt}={expected} missing")
    if before.pop(option, "n") != "n" or after.pop(option, None) != "m":
        raise ValueError(f"{queue} must be absent/disabled before and modular after")
    if queue == "pie":
        # This dependent symbol may become visible only when PIE is selected.
        sibling = "CONFIG_NET_SCH_FQ_PIE"
        if before.pop(sibling, "n") != "n" or after.pop(sibling, "n") != "n":
            raise ValueError("FQ-PIE must stay off in the independent PIE experiment")
    if before != after:
        changed = sorted(key for key in before.keys() | after.keys()
                         if before.get(key) != after.get(key))
        raise ValueError("unexpected config difference: " + ", ".join(changed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", choices=tuple(QUEUES), default="cake")
    sub = parser.add_subparsers(dest="command", required=True)
    edit = sub.add_parser("overlay")
    edit.add_argument("path", type=pathlib.Path)
    check = sub.add_parser("verify")
    check.add_argument("baseline", type=pathlib.Path)
    check.add_argument("candidate", type=pathlib.Path)
    args = parser.parse_args()
    try:
        if args.command == "overlay":
            args.path.write_text(overlay(args.path.read_text(encoding="utf-8"), args.queue), encoding="utf-8")
        else:
            verify(args.baseline.read_text(encoding="utf-8"), args.candidate.read_text(encoding="utf-8"), args.queue)
            print(f"Same normalized configuration except {QUEUES[args.queue][0]}=n -> m")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{args.queue} scope check failed: {exc}\n")


if __name__ == "__main__":
    main()
