#!/usr/bin/env python3
"""Replay stock PJZ110 .202 import checks against same-run OEM evidence; never loads modules."""
import argparse
import base64
from collections import Counter
import gzip
import io
import json
from pathlib import Path, PurePosixPath
import re
import runpy
import sys
import zipfile

AUDIT = runpy.run_path(str(Path(__file__).with_name("audit-preview01-oem.py")))
PIN = "ff9c2441145fe3440e79fc4688d09c86a6583d42019679bb306860ac0c811dae"
BUILD = "PJZ110_17.0.1.202(CN01)"
FINGERPRINT = "OnePlus/PJZ110/OP5D0DL1:17/CP2A.260605.016/V.569eeef-2fa606a-2fc7f15:user/release-keys"
HOOK = "__tracepoint_android_vh_mm_get_zone_mark"
ITER = "__traceiter_android_vh_mm_get_zone_mark"
PARTITIONS = {"vendor_boot", "vendor_dlkm", "system_dlkm"}


def sha(data):
    return AUDIT["digest"](data)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def unpack(record):
    require(record["encoding"] == "base64+gzip", "unknown stock evidence encoding")
    size = record["expanded_bytes"]
    require(type(size) is int and 0 < size <= 8 * 1024 * 1024, "invalid stock record size")
    compressed = base64.b64decode(record["base64"], validate=True)
    require(sha(compressed) == record["gzip_sha256"], "bad stock record gzip SHA-256")
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(size + 1)
    require(len(raw) == size and sha(raw) == record["expanded_sha256"],
            "bad stock record expanded length or SHA-256")
    return json.loads(raw)


def intake(path):
    with path.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    require(sha(raw) == PIN, "wrong pinned stock .202 evidence SHA-256")
    envelope = json.loads(raw)
    require(envelope["schema_version"] == 1, "unknown stock evidence version")
    idx = unpack(envelope["files"]["module_index"])
    require(idx["schema_version"] == 1 and idx["caller_asserted_build"] == BUILD
            and idx["caller_asserted_fingerprint"] == FINGERPRINT,
            "wrong stock build, fingerprint or schema")
    layers = idx["partitions"]
    require(layers.keys() == PARTITIONS and all(p["modules"] for p in layers.values()),
            "stock module partition inventory incomplete")
    return idx, unpack(envelope["files"]["provider_check"])["records"]


def linked_module(row):
    return row and row["owner"] != "vmlinux"


def verified_stock_providers(index, record, partition, consumer, symbol, crc):
    if [partition, consumer, crc] not in record["stock_consumers"]:
        return set()
    consumer_name = index["partitions"][partition]["modules"][consumer]["info"]["name"][0]
    providers = set()
    for layer, path, value, name, digest in record["actual_stock_exporters"]:
        if value == crc and name != consumer_name:
            module = index["partitions"][layer]["modules"][path]
            require(module["sha256"] == digest and module["info"]["name"] == [name],
                    "stock exporter identity not tied to module inventory: " + symbol)
            providers.add((name, digest))
    return providers


def compare(index, stock, linked):
    counts = Counter()
    blockers = []
    hook_consumers = []
    participating = 0
    for partition, layer in sorted(index["partitions"].items()):
        for path, module in sorted(layer["modules"].items()):
            participating += 1
            for symbol, crc in sorted(module["modversions"].items()):
                row = linked.get(symbol)
                if symbol == HOOK:
                    hook_consumers.append([partition, path, crc])
                if crc == "0x00000000":
                    reason = "zero_stock_crc"
                elif row and row["owner"] == "vmlinux":
                    if row["crc"] == crc:
                        counts["candidate_vmlinux_crc_exact"] += 1
                        continue
                    reason = "candidate_vmlinux_crc_mismatch"
                elif linked_module(row) and row["crc"] == crc:
                    counts["candidate_modular_link_row_crc_exact_bytes_not_checked"] += 1
                    continue
                else:
                    record = stock.get(symbol)
                    providers = verified_stock_providers(index, record, partition, path, symbol, crc) if record else set()
                    prev = [row["crc"], row["owner"]] if row else None
                    if len(providers) == 1 and record["reference"] == prev:
                        counts["retained_stock_provider_crc_exact_load_order_not_checked"] += 1
                        continue
                    reason = ("stock_provider_not_unique_or_missing" if len(providers) != 1
                              else "candidate_modular_row_changed")
                counts[reason] += 1
                blockers.append({"partition": partition, "module": path, "symbol": symbol,
                                 "stock_crc": crc, "candidate": row, "reason": reason})

    require(participating > 0 and counts, "empty stock replay")
    expected = {(partition, "oplus_bsp_zram_opt.ko", "0xb74f2db0")
                for partition in ("vendor_boot", "vendor_dlkm")}
    require(len(hook_consumers) == 2 and
            {(p, PurePosixPath(m).name, c) for p, m, c in hook_consumers} == expected,
            "unexpected scope or CRC of measured stock hook consumers")
    for symbol in (HOOK, ITER):
        row = linked.get(symbol)
        if not (row and row["owner"] == "vmlinux" and row["export"] == "EXPORT_SYMBOL_GPL"
                and row["crc"] != "0x00000000"):
            blockers.append({"symbol": symbol, "candidate": row, "reason": "missing_generated_kmi_pair"})
    return {"stock_target": BUILD, "stock_fingerprint": FINGERPRINT,
            "stock_module_instances": participating, "stock_modversion_instances": counts.total(),
            "counts": dict(counts), "blockers": blockers, "measured_stock_hook_consumers": hook_consumers,
            "generated_hook": linked.get(HOOK), "generated_traceiter": linked.get(ITER),
            "offline_stock_import_screen_passed": not blockers,
            "target_firmware_abi_verified": False, "flashable": False}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for field in ("stock", "evidence"):
        ap.add_argument("--" + field, type=Path, required=True)
    for field in ("evidence-sha", "source", "control"):
        ap.add_argument("--" + field, required=True)
    args = ap.parse_args()
    try:
        for value, n in ((args.evidence_sha, 64), (args.source, 40), (args.control, 40)):
            require(re.fullmatch(r"[0-9a-f]{"+str(n)+r"}", value), "invalid expected hash")
        index, stock = intake(args.stock)
        get = AUDIT["get"]
        with AUDIT["check_zip"](args.evidence, args.evidence_sha) as evidence:
            lock = json.loads(get(evidence, "preview-source-lock.json"))
            require(get(evidence, "common.sha").decode().strip() == args.source == lock["source"]["sha"]
                    and get(evidence, "common.tree").decode().strip() == lock["source"]["tree"]
                    and get(evidence, "control.sha").decode().strip() == args.control,
                    "source, tree or control disagrees with pinned CI inputs")
            raw = get(evidence, "Module.symvers")
        result = compare(index, stock, AUDIT["kmi"].parse_symvers(raw))
        result.update(source=args.source, control=args.control, evidence_sha256=args.evidence_sha,
                      modsymvers_sha256=sha(raw), stock_evidence_sha256=PIN)
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, zipfile.BadZipFile) as exc:
        print("Invalid stock replay evidence: " + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(not result["offline_stock_import_screen_passed"])


if __name__ == "__main__":
    raise SystemExit(main())
