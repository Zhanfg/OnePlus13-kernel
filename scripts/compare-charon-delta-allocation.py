#!/usr/bin/env python3
"""Compare same-build Delta ledgers from one verified evidence archive.

Compare one disarmed and one armed serial of the same topology and fixture.
This is not total system RAM, and the caller must verify archive provenance.
"""
import argparse
import json
import re
from pathlib import Path

FIELDS = ("zpool", "context", "read", "base", "record", "tfm", "encoder", "owned")
PHASES = ("baseline", "live", "released", "reset")
ROW = re.compile(r"^CHARON_DELTA_ACCOUNT phase=(\w+) " +
                 " ".join(f"{key}=(\\d+)" for key in FIELDS) + "$", re.M)
BAD = re.compile(r"CHARON_DELTA_GUEST_FAIL|Kernel panic|WARNING:|BUG:|possible circular locking")


def parse(serial, *, armed, cpus):
    if BAD.search(serial) or serial.count("CHARON_DELTA_GUEST_PASS") != 1:
        raise ValueError("guest did not pass cleanly")
    if len(re.findall(rf"SMP: Total of {cpus} processors activated\.", serial)) != 1:
        raise ValueError("guest CPU count differs from expected topology")
    entries = ROW.findall(serial)
    if tuple(row[0] for row in entries) != PHASES:
        raise ValueError("expected one ordered row per checkpoint")
    results = {}
    for phase, *raw in entries:
        fields = dict(zip(FIELDS, map(int, raw)))
        if fields["zpool"] % 4096 or fields["owned"] != sum(fields[k] for k in FIELDS[1:-1]):
            raise ValueError(f"allocation total mismatch at {phase}")
        if phase in ("baseline", "reset") and (fields["zpool"] or fields["owned"]):
            raise ValueError(f"unexpected retained allocation at {phase}")
        if not armed and fields["owned"]:
            raise ValueError("disarmed control has Delta-owned allocation")
        if armed and phase == "live" and not (fields["base"] and fields["record"]):
            raise ValueError("armed record or base missing")
        if phase == "released" and (fields["base"] or fields["record"]):
            raise ValueError("released checkpoint retains record or base")
        results[phase] = fields
    records = re.findall(r"^CHARON_DELTA_RECORD enabled=([01]) base=(\d+) "
                         r"before=(\d+) after=(\d+) exact=1$", serial, re.M)
    if len(records) != 2 or records[0] != records[1]:
        raise ValueError("missing or inconsistent verified records")
    enabled, base, before, after = map(int, records[0])
    if enabled != armed or not before > base > 0 or after != (base if armed else before):
        raise ValueError("ordinary payload does not match mode")
    return results, (base, before, after)


def compare(control, candidate, cpus):
    a, (base_a, before_a, after_a) = parse(control, armed=0, cpus=cpus)
    b, (base_b, before_b, after_b) = parse(candidate, armed=1, cpus=cpus)
    if (base_a, before_a) != (base_b, before_b):
        raise ValueError("the starting compressed input differs")
    phases = {}
    for phase in PHASES:
        x, y = a[phase], b[phase]
        phases[phase] = {
            "zsmalloc_backing_change_bytes": y["zpool"] - x["zpool"],
            "delta_owned_change_bytes": y["owned"] - x["owned"],
            "tracked_allocation_change_bytes":
                y["zpool"] + y["owned"] - x["zpool"] - x["owned"],
        }
    return {"cpu_count": cpus, "ordinary_payload_change_bytes": after_b - after_a,
            "checkpoints": phases, "scope": "tracked allocation only; excludes setup peak and global allocator overhead"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("disarmed_serial", type=Path)
    cli.add_argument("armed_serial", type=Path)
    cli.add_argument("--cpus", type=int, default=2)
    args = cli.parse_args()
    if args.cpus < 1:
        cli.error("--cpus must be positive")
    try:
        result = compare(args.disarmed_serial.read_text(), args.armed_serial.read_text(), args.cpus)
    except (OSError, UnicodeError, ValueError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
