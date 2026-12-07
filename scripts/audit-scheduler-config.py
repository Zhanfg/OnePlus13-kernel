#!/usr/bin/env python3
"""Inventory scheduler build selectors for the SCHED-001 compatibility rule."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

SELECTORS = {
    "hmbird": "CONFIG_HMBIRD_SCHED",
    "sched_ext": "CONFIG_SCHED_CLASS_EXT",
}
MAX_BYTES = 1024 * 1024
ASSIGN = re.compile(r"(CONFIG_[A-Z0-9_]+)=(.*)")
UNSET = re.compile(r"# (CONFIG_[A-Z0-9_]+) is not set")


def evaluate(path, expected=None):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular configuration file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("empty or oversized configuration")
    seen = {}
    known = set(SELECTORS.values())
    for line in raw.decode("utf-8").splitlines():
        assign, unset = ASSIGN.fullmatch(line), UNSET.fullmatch(line)
        if assign:
            name, value = assign.groups()
        elif unset:
            name, value = unset[1], "n"
        else:
            token = re.match(r"^\s*(?:#\s*)?(CONFIG_[A-Z0-9_]+)\b", line)
            if token and token[1] in known:
                raise ValueError(f"malformed scheduler selector: {token[1]}")
            continue
        if name not in known:
            continue
        if name in seen:
            raise ValueError(f"duplicate scheduler selector: {name}")
        if value not in ("y", "n"):
            raise ValueError(f"unexpected non-boolean scheduler selector: {name}")
        seen[name] = value

    chosen = sorted(k for k, name in SELECTORS.items() if seen.get(name) == "y")
    states = {k: {"symbol": name, "value": seen.get(name),
                  "evidence": "declared" if name in seen else "not-listed"}
              for k, name in SELECTORS.items()}
    if len(chosen) == 2:
        observation = "both-selected"
        status = 1
    elif len(chosen) == 1:
        observation = "one-selected"
        status = 1 if expected and chosen[0] != expected else 0
    else:
        observation = "none-selected" if len(seen) == 2 else "undetermined"
        status = 2
    report = {
        "rule": "SCHED-001", "scope": "build-configuration-only",
        "config_sha256": hashlib.sha256(raw).hexdigest(),
        "selectors": states, "observation": observation, "selected": chosen,
        "expected": expected, "expected_match": None if expected is None else chosen == [expected],
        "runtime_verified": False, "source_pairing_verified": False, "kmi_verified": False,
    }
    return status, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--expect", choices=SELECTORS, help="expected single selected scheduler")
    args = parser.parse_args()
    try:
        code, report = evaluate(args.config, args.expect)
    except (OSError, ValueError) as exc:
        print(f"scheduler evidence not evaluated: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
