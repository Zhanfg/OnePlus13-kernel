#!/usr/bin/env python3
"""Offline Preview 01 output audit; never authorizes flashing."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import zipfile

spec = importlib.util.spec_from_file_location(
    "charon_kmi", Path(__file__).with_name("compare-kmi-symbols.py"))
kmi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kmi)

MARKER = b"~Module signature appended~\n"
OPT_MODULE_OWNERS = {"net/netfilter/ipset/ip_set", "net/sched/sch_pie"}
MAX_MEMBER = 128 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(value, label):
    if not value:
        raise ValueError(label)


def get(archive, name):
    matches = [zi for zi in archive.infolist() if zi.filename == name]
    require(len(matches) == 1 and 0 < matches[0].file_size <= MAX_MEMBER,
            "missing, duplicated, empty or oversized member: " + name)
    return archive.read(matches[0])


def check_zip(path, expected):
    with path.open("rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest()
    require(expected == actual, f"artifact SHA-256 mismatch: {path.name}")
    return zipfile.ZipFile(path)


def module_trailer(data):
    if not data.endswith(MARKER) or len(data) <= len(MARKER) + 12:
        return False
    suffix = data[-len(MARKER)-12:-len(MARKER)]
    size = int.from_bytes(suffix[8:], "big")
    return bool(suffix[2] == 2 and not any(suffix[:2] + suffix[3:8]) and
                0 < size < len(data) - len(MARKER) - 12)


def compare(reference, candidate):
    differences = kmi.compare(reference, candidate, sorted(reference))
    additions = {name: row for name, row in candidate.items() if name not in reference}
    unexpected = sorted(name for name, row in additions.items()
                        if row["owner"] not in OPT_MODULE_OWNERS or
                        row["export"] != "EXPORT_SYMBOL_GPL" or row["crc"] == "0x00000000")
    return differences, additions, unexpected


def run(args):
    with check_zip(args.stock, args.stock_sha) as stock, \
         check_zip(args.evidence, args.evidence_sha) as evidence, \
         check_zip(args.inputs, args.inputs_sha) as inputs:
        before, after = get(stock, "Module.symvers"), get(evidence, "Module.symvers")
        old, new = kmi.parse_symvers(before), kmi.parse_symvers(after)
        issues, additions, unexpected = compare(old, new)
        lock = json.loads(get(evidence, "preview-source-lock.json"))
        require(get(inputs, "preview-source-lock.json") ==
                get(evidence, "preview-source-lock.json"), "bundle source-lock mismatch")
        source = get(evidence, "common.sha").decode().strip()
        control = get(evidence, "control.sha").decode().strip()
        require(source == args.source == lock["source"]["sha"] and control == args.control,
                "full OEM CI source or control does not match admission inputs")
        require(get(evidence, "common.tree").decode().strip() == lock["source"]["tree"],
                "staged source tree does not match lock")
        config = get(inputs, "final.config")
        require(config == get(evidence, "final.config"), "Image configuration copy differs")
        image_sha = digest(get(inputs, "Image"))
        require(image_sha == get(evidence, "Image.sha256").decode().split()[0],
                "Image digest mismatch")
        require(get(inputs, "DO_NOT_FLASH.txt") == get(evidence, "DO_NOT_FLASH.txt"),
                "offline-only warning differs")
        manifests = {}
        inventory = json.loads(get(inputs, "optional-module-inventory.json"))
        names = sorted({Path(p).name for p in lock["required_new_modules"]})
        require(list(sorted(inventory)) == names, "optional module inventory scope changed")
        for name in names:
            entry = inventory[name]
            if len(entry) != 1:
                manifests[name] = {"passed": False, "digests": entry, "issue": "missing or ambiguous"}
                continue
            raw = get(inputs, "modules/" + name)
            require(digest(raw) == entry[0], "module digest mismatch: " + name)
            manifests[name] = {"passed": module_trailer(raw), "sha256": entry[0]}
        passed = not (issues or unexpected) and all(x["passed"] for x in manifests.values())
        return passed, {
            "source": source, "control": control, "image_sha256": image_sha,
            "config_sha256": digest(config),
            "reference_scope": "pinned OEM ColorOS 16 comparison only",
            "reference_exports": len(old), "candidate_exports": len(new),
            "changes_to_existing_exports": issues, "observed_new_exports": sorted(additions),
            "unexpected_new_exports": unexpected, "structural_module_signatures": manifests,
            "offline_screen_passed": passed, "target_firmware_abi_verified": False,
            "flashable": False,
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for label in ("stock", "evidence", "inputs"):
        ap.add_argument("--" + label, type=Path, required=True)
        ap.add_argument("--" + label + "-sha", required=True)
    for name in ("source", "control"):
        ap.add_argument("--" + name, required=True)
    args = ap.parse_args()
    try:
        passed, report = run(args)
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, IndexError) as exc:
        print("Invalid preview evidence: " + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
