#!/usr/bin/env python3
"""Compare isolated 4K OEM CI evidence without needing kernel binaries."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SHA256_LINE = re.compile(r"([0-9a-f]{64})  (.+)")
REQUIRED = ("resolved.xml", "final.config", "vmlinux.symvers")
OPTIONAL = "Module.symvers"


def read(directory, name, *, max_bytes=16 * 1024 * 1024):
    path = directory / name
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"{path}: expected a regular evidence file")
    with path.open("rb") as file:
        content = file.read(max_bytes + 1)
    if not content or len(content) > max_bytes:
        raise ValueError(f"{path}: empty or oversized evidence file")
    return content


def field(directory, name, *, max_bytes=4096):
    return read(directory, name, max_bytes=max_bytes).decode("utf-8").rstrip("\n")


def recorded_digest(directory, name):
    match = SHA256_LINE.fullmatch(field(directory, name + ".sha256"))
    if not match or match[2].split("/")[-1] != name:
        raise ValueError(f"{directory / (name + '.sha256')}: invalid or wrong target")
    return match[1]


def load(directory):
    meta = {name: field(directory, name) for name in (
        "control.sha", "build-profile.txt", "common-build-target.txt", "sync.ok"
    )}
    if not re.fullmatch(r"[0-9a-f]{40}", meta["control.sha"]):
        raise ValueError(f"{directory}: invalid control commit")
    if meta["sync.ok"] != meta["control.sha"]:
        raise ValueError(f"{directory}: sync and control commits disagree")
    if (meta["build-profile.txt"], meta["common-build-target.txt"]) != (
        "candidate-common", "//common:kernel_aarch64"
    ):
        raise ValueError(f"{directory}: expected the isolated 4K candidate profile")
    names = REQUIRED
    if any((directory / (OPTIONAL + suffix)).exists() or
           (directory / (OPTIONAL + suffix)).is_symlink()
           for suffix in ("", ".sha256")):
        names += (OPTIONAL,)
    for name in names:
        digest = hashlib.sha256(read(directory, name)).hexdigest()
        if name.endswith(".symvers") and digest != recorded_digest(directory, name):
            raise ValueError(f"{directory / name}: checksum mismatch")
        meta[name] = digest
    # The actual Image is deliberately absent; compare the producer's claims only.
    meta["reported_image_sha256"] = recorded_digest(directory, "Image")
    return meta


def compare(left, right):
    fields = ("control.sha", "resolved.xml", "final.config", "vmlinux.symvers",
              OPTIONAL, "reported_image_sha256")
    rows = {}
    for field_name in fields:
        a, b = left.get(field_name), right.get(field_name)
        rows[field_name] = {
            "left": a, "right": b,
            "result": "not_comparable" if a is None or b is None else
                      "match" if a == b else "different",
        }
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    args = parser.parse_args()
    try:
        rows = compare(load(args.left), load(args.right))
    except (OSError, ValueError) as exc:
        print(f"Invalid evidence: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "comparisons": rows,
        "scope": "Local text evidence and CI-reported Image hashes only; "
                 "not independent Image, KMI, runtime, or reproducibility verification.",
    }, indent=2))
    return int(any(row["result"] == "different" for row in rows.values()))


if __name__ == "__main__":
    sys.exit(main())
