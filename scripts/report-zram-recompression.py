#!/usr/bin/env python3
"""Account for known secondary-stream pages in the Charon ARM64 guest lab."""
import argparse
import hashlib
import json
import re
from pathlib import Path

PAGE = 4096
LZ4KD_WORKSPACE = 8192  # encode_state_bytes_min() in the pinned 6.6 source.
ROW = re.compile(
    r"CHARON_NATIVE_RECOMP algo=(zstd-page|lz4kd) slots=(\d+) "
    r"compressed=(\d+)->(\d+) pool=(\d+)->(\d+)(?: elapsed_ns=(\d+))?"
)
ZSTD = re.compile(r"\bzstd-page: cctx=(\d+) generic-cctx=\d+ dctx=(\d+) bytes per transform$")
CPUS = re.compile(r"\bsmp: Brought up \d+ nodes?, (\d+) CPUs?$")


def rounded(value):
    return ((value + PAGE - 1) // PAGE) * PAGE


def unique(matches, name):
    values = list(matches)
    if len(values) != 1:
        raise ValueError(f"expected exactly one {name}, got {len(values)}")
    return values[0]


def measure(log):
    lines = log.splitlines()
    if lines.count("CHARON_NATIVE_RECOMP_PASS") != 1 or lines.count("CHARON_GUEST_PASS") != 1:
        raise ValueError("missing unique guest and recompression pass markers")
    if any("CHARON_NATIVE_RECOMP_FAIL" in line or "CHARON_GUEST_FAIL" in line for line in lines):
        raise ValueError("guest reported failure")
    [cpu_text] = unique((match.groups() for line in lines if (match := CPUS.search(line))), "CPU count")
    cpus = int(cpu_text)
    if not 0 < cpus <= 128:
        raise ValueError("implausible CPU count")
    cctx, dctx = map(int, unique(
        (match.groups() for line in lines if (match := ZSTD.search(line))), "ZSTD workspace"
    ))
    if not (0 < cctx <= 16 * 1024 * 1024 and 0 < dctx <= 16 * 1024 * 1024):
        raise ValueError("implausible workspace")
    per_cpu = {
        "zstd-page": 2 * PAGE + rounded(cctx) + rounded(dctx),
        "lz4kd": 2 * PAGE + rounded(LZ4KD_WORKSPACE),
    }
    matrix = lines.count("CHARON_NATIVE_RECOMP_MATRIX_PASS")
    if matrix > 1:
        raise ValueError("duplicate matrix pass")
    sizes = (256, 1024, 3072) if matrix else (256,)
    trials = {}
    for line in lines:
        if not line.startswith("CHARON_NATIVE_RECOMP algo="):
            continue
        m = ROW.fullmatch(line)
        if not m:
            raise ValueError("malformed recompression row")
        algo, *numbers = m.groups()
        slots, compressed_before, compressed_after, pool_before, pool_after = map(int, numbers[:5])
        elapsed = int(numbers[5]) if numbers[5] is not None else None
        key = (slots, algo)
        if matrix and (elapsed is None or not (0 < elapsed <= 180_000_000_000)):
            raise ValueError("missing or implausible recompression timing")
        if key in trials or slots not in sizes or not (0 < compressed_after <= compressed_before <= slots * PAGE):
            raise ValueError(f"invalid or duplicate {algo} measurement")
        if not (pool_before >= compressed_before and pool_after >= compressed_after
                and pool_before % PAGE == 0 and pool_after % PAGE == 0):
            raise ValueError(f"nonphysical {algo} pool measurement")
        stream = cpus * per_cpu[algo]
        trials[key] = dict(
            elapsed_ns=elapsed,
            logical_bytes=slots * PAGE, compressed_before=compressed_before,
            compressed_after=compressed_after, pool_before=pool_before, pool_after=pool_after,
            pool_saved=pool_before - pool_after, known_secondary_stream_bytes=stream,
            net_saved_upper_bound=pool_before - pool_after - stream,
        )
    if set(trials) != {(size, algo) for size in sizes for algo in per_cpu}:
        raise ValueError("both algorithm trials required at each size")
    grid = []
    for size in sizes:
        cells = {algo: trials[size, algo] for algo in per_cpu}
        a, b = cells.values()
        if any(a[key] != b[key] for key in ("logical_bytes", "compressed_before", "pool_before")):
            raise ValueError(f"trials do not start with the same LZ4 baseline at {size} slots")
        grid.append({"slots": size, "algorithms": cells})
    return {"schema_version": 2, "online_cpus": cpus, "page_bytes": PAGE,
            "scope": "synthetic guest; stream pages only; elapsed is whole sysfs call, not per-page or device latency",
            "sizes": grid}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial", type=Path)
    parser.add_argument("--expected-cpus", type=int)
    args = parser.parse_args()
    try:
        with args.serial.open("rb") as handle:
            raw = handle.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("serial log exceeds analysis limit")
        report = measure(raw.decode("utf-8", errors="replace"))
        if args.expected_cpus is not None and report["online_cpus"] != args.expected_cpus:
            raise ValueError("guest online CPU count differs from requested topology")
    except (OSError, ValueError) as e:
        parser.exit(1, f"recompression evidence: {e}\n")
    report["serial_sha256"] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
