#!/usr/bin/env python3
"""Check GKI/optional module CRC providers using only same-run OEM artifact bytes."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).parent


def require(ok, message):
    if not ok:
        raise ValueError(message)


def module_owner(value):
    # Module.symvers owners are build paths, optionally suffixed ".ko".
    # Do not normalize hyphens: candidate files are checked by exact name.
    return Path(value).name.removesuffix(".ko") + ".ko"


def compare(linked, actual, graph):
    require(linked and actual, "empty candidate link table or module inventory")
    exports = defaultdict(list)
    for name, record in sorted(actual.items()):
        for symbol, crc in sorted(record["provided"].items()):
            exports[symbol].append((name, crc))

    def reachable(name):
        pending = list(graph.get(name, []))
        seen = set()
        while pending:
            peer = pending.pop()
            if peer not in seen:
                seen.add(peer)
                pending.extend(graph.get(peer, []))
        return seen

    unresolved, invalid_exports, missing_edges = [], [], []
    counts = defaultdict(int)
    for name, record in sorted(actual.items()):
        deps = reachable(name)
        for symbol, crc in sorted(record["provided"].items()):
            row = linked.get(symbol)
            if len(exports[symbol]) != 1:
                why = "duplicate_packaged_export"
            elif crc == "0x00000000":
                why = "zero_export_crc"
            elif not row:
                why = "packaged_export_absent_from_link_table"
            elif row["owner"] == "vmlinux" or module_owner(row["owner"]) != name:
                why = "packaged_export_disagrees_with_link_owner"
            elif row["crc"] != crc:
                why = "packaged_export_disagrees_with_link_crc"
            else:
                counts["actual_linked_module_export"] += 1
                continue
            invalid_exports.append([name, symbol, crc, why])

        for symbol, crc in sorted(record["required"].items()):
            row = linked.get(symbol)
            peers = exports.get(symbol, [])
            if crc == "0x00000000":
                why = "zero_import_crc"
            elif not row:
                why = "import_absent_from_link_table"
            elif row["crc"] != crc:
                why = "link_crc_mismatch"
            elif row["owner"] == "vmlinux":
                if not peers:
                    counts["linked_vmlinux_crc_exact"] += 1
                    continue
                why = "ambiguous_packaged_and_vmlinux_provider"
            elif len(peers) != 1:
                why = "ambiguous_packaged_providers" if peers else "linked_modular_provider_not_in_artifact"
            else:
                provider, export_crc = peers[0]
                if provider == name:
                    why = "self_provider"
                elif provider != module_owner(row["owner"]) or export_crc != crc:
                    why = "packaged_provider_owner_or_crc_mismatch"
                else:
                    counts["actual_packaged_provider_and_link_crc_exact"] += 1
                    if name in graph and provider not in deps:
                        missing_edges.append([name, symbol, provider])
                    elif name not in graph:
                        counts["packaged_crc_exact_consumer_dep_index_unavailable"] += 1
                    continue
            unresolved.append([name, symbol, crc, why])
    return {"counts": dict(counts), "unresolved_imports": unresolved,
            "invalid_actual_exports": invalid_exports, "provider_outside_dependency_closure": missing_edges,
            "measured_byte_and_link_crc_screen_passed": not (unresolved or invalid_exports or missing_edges),
            "abi_on_device_verified": False, "flashable": False}


def collect(z, compact, d):
    C = runpy.run_path(str(HERE/"audit-preview01-gki-cohort.py"))
    T = runpy.run_path(str(HERE/"trace-preview01-export-consumers.py"))
    get = C["A"]["get"]
    sha = C["sha"]
    manifest, indexes = C["load_cohort"](z)
    require(get(z,"gki-cohort/inventory.json") == get(compact,"preview-gki-cohort.json"),
            "wrong same-run cohort inventory")
    all_files = dict(manifest["modules"])
    for name in all_files:
        all_files[name] = ("gki-cohort/modules/", all_files[name]["sha256"])

    optional = json.loads(get(z, "optional-module-inventory.json"))
    lock = json.loads(get(z, "preview-source-lock.json"))
    required = {Path(p).name for p in lock["required_new_modules"]}
    require(required == optional.keys(), "wrong required optional module set")
    for name, hashes in optional.items():
        require(C["NAME"].fullmatch(name) and len(hashes) == 1, "ambiguous optional module")
        value = get(z, "modules/"+name)
        require(sha(value) == hashes[0] and 0 < len(value) <= 32*1024*1024,
                "invalid optional payload digest or length")
        if name in all_files:
            require(hashes[0] == all_files[name][1], "same name refers to distinct module bytes")
        else:
            all_files[name] = ("modules/", hashes[0])
    actual = {}
    for name, (prefix, digest) in sorted(all_files.items()):
        data = get(z, prefix+name)
        require(data[:6] == b"\x7fELF\x02\x01" and data[16:20] == b"\x01\x00\xb7\x00",
                "not a relocatable little-endian ARM64 module: "+name)
        (d/name).write_bytes(data)
        actual.update(T["scan"](d,{name:[digest]},T["query_kmod"]))
        (d/name).unlink()
    require(any(m["required"] for m in actual.values()), "no versioned imports found")
    return actual, C["dep_graph"](indexes.get("modules.dep",""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("bundle", "evidence"):
        parser.add_argument("--"+field, type=Path, required=True)
    for field in ("bundle-sha", "evidence-sha", "source", "control"):
        parser.add_argument("--"+field, required=True)
    a = parser.parse_args()
    C = runpy.run_path(str(HERE/"audit-preview01-gki-cohort.py"))
    A = C["A"]
    get = A["get"]
    sha = C["sha"]
    try:
        with A["check_zip"](a.bundle,a.bundle_sha) as z, A["check_zip"](a.evidence,a.evidence_sha) as compact:
            raw_lock = get(z,"preview-source-lock.json")
            lock = json.loads(raw_lock)["source"]
            require(raw_lock == get(compact,"preview-source-lock.json") and
                    a.source == lock["sha"] == get(compact,"common.sha").decode().strip() and
                    lock["tree"] == get(compact,"common.tree").decode().strip() and
                    a.control == get(compact,"control.sha").decode().strip(),
                    "candidate CI lock mismatch")
            image_sha = sha(get(z,"Image"))
            require(image_sha == get(compact,"Image.sha256").decode().split()[0], "candidate Image mismatch")
            symvers = get(compact,"Module.symvers")
            linked = A["kmi"].parse_symvers(symvers)
            with tempfile.TemporaryDirectory(prefix="charon-cohort-imports-") as tmp:
                actual, graph = collect(z,compact,Path(tmp))
            result = compare(linked,actual,graph)
            result.update(source=a.source, control=a.control, image_sha256=image_sha,
                          symvers_sha256=sha(symvers), module_sha256={n:r["sha256"] for n,r in actual.items()},
                          bundle_sha256=a.bundle_sha, evidence_sha256=a.evidence_sha)
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError,
            zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        parser.exit(2, "Rejected same-run module ABI evidence: "+str(exc)+"\n")
    print(json.dumps(result,indent=2,sort_keys=True))
    return int(not result["measured_byte_and_link_crc_screen_passed"])


if __name__ == "__main__":
    raise SystemExit(main())
