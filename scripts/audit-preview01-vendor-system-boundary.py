#!/usr/bin/env python3
"""Trace retained stock vendor references into the matching Charon 6.6 GKI cohort."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path, PurePosixPath
import runpy
import zipfile

HERE = Path(__file__).parent
CANDIDATE_PIN = "10da072b7966b5cb1efa76d9ec848a8a124bc4c97f330832c35072b4594d02e9"
CLOSURE_PIN = "10433e7385c01f8ddc1ff9dab730ec0e3fb73272b2a3b5ed60fed7e4fdc34444"
EVIDENCE_PIN = "4417fb56ffec90593b653f63a574dccaae313613f259a0ce59600cfebd55a9a8"
SOURCE = "6f1ecdf646e9e19361ef399fe72b3c6805fea82d"
CONTROL = "7b6c18d6f2e4c8bf84c7b28f60c4fe1517b03e09"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def basename(value):
    return PurePosixPath(value).name


def inventory(layer):
    binaries = {basename(path): row for path, row in layer["modules"].items()}
    need(len(binaries) == len(layer["modules"]), "ambiguous stock module basename")
    return binaries


def get_index(layer, name, sha):
    rows = [v for k, v in layer["load_indexes"].items() if basename(k) == name]
    need(len(rows) == 1 and sha(rows[0]["text"].encode()) == rows[0]["sha256"],
         "stock load index missing or checksum mismatch: "+name)
    return rows[0]["text"]


def reachable(graph, roots):
    result = set()
    todo = list(roots)
    while todo:
        name = todo.pop()
        if name not in result:
            result.add(name)
            todo.extend(graph.get(name, []))
    return result


def trace(stock, actual, linked, system_reached, cohort):
    partitions = stock["partitions"]
    systems = set(inventory(partitions["system_dlkm"]))
    vendors = {k:inventory(partitions[k]) for k in ("vendor_boot","vendor_dlkm")}
    need(systems and actual and linked, "empty comparison scope")
    exports = defaultdict(list)
    for name,row in sorted(actual.items()):
        for sym,crc in sorted(row["provided"].items()):
            exports[sym].append((name,crc))
    result = {"missing_stock_system_basenames":sorted(systems-actual.keys()),
              "candidate_only_basenames":sorted(actual.keys()-systems),
              "exact_duplicate_candidate_and_vendor_basenames":sorted(set().union(*vendors.values())&actual.keys()),
              "partition_counts":{}, "cross_partition_imports":[]}
    issues = []
    for part, modules in vendors.items():
        layer = partitions[part]
        roots_text = get_index(layer,"modules.load",cohort["sha"])
        root_tokens = [row.split("#",1)[0].strip() for row in roots_text.splitlines()]
        root_counts = Counter(cohort["path_name"](row) for row in root_tokens if row)
        roots = set(root_counts)
        result.setdefault("existing_stock_duplicate_root_entries",{})[part] = {
            name: count for name,count in sorted(root_counts.items()) if count > 1}
        graph = cohort["dep_graph"](get_index(layer,"modules.dep",cohort["sha"]))
        normal = reachable(graph,roots)
        seen = Counter(normal_roots=len(roots),normal_closure=len(normal),vendor_modules=len(modules))
        for name,row in sorted(modules.items()):
            for sym,crc in sorted(row["modversions"].items()):
                seen["versioned_imports"] += 1
                linked_row = linked.get(sym)
                owner = linked_row["owner"] if linked_row else ""
                filename = basename(owner).removesuffix(".ko")+".ko" if owner and owner!="vmlinux" else ""
                candidates = exports.get(sym,[])
                if filename not in systems|actual.keys() and not candidates:
                    seen["outside_candidate_system_provider_scope"] += 1
                    continue
                entry = dict(partition=part,consumer=name,symbol=sym,crc=crc,linked_provider=filename or None,
                             actual_candidate_providers=candidates,stock_normal_path=name in normal,
                             stock_hard_edge=filename in graph.get(name,[]),
                             candidate_provider_normal_path=filename in system_reached)
                why=[]
                if (not linked_row or linked_row["crc"]!=crc or crc=="0x00000000" or
                        candidates!=[(filename,crc)]):
                    why.append("candidate_provider_not_unique_exact_link_owner_and_crc")
                if name in normal and part=="vendor_boot":
                    why.append("system_provider_referenced_in_vendor_ramdisk_static_normal_path")
                if name in normal and part=="vendor_dlkm":
                    if filename not in reachable(graph,graph.get(name,[])):
                        why.append("stock_normal_vendor_index_does_not_reach_provider")
                    if filename not in system_reached:
                        why.append("candidate_system_index_does_not_reach_provider")
                if why:
                    issues.append({**entry,"reasons":why})
                else:
                    seen["exact_candidate_system_provider_imports"] += 1
                result["cross_partition_imports"].append(entry)
        result["partition_counts"][part]=dict(seen)
    result.update(issues=issues,scope_passed=bool(result["cross_partition_imports"]) and not (
        issues or result["missing_stock_system_basenames"] or result["exact_duplicate_candidate_and_vendor_basenames"]),
        all_retained_vendor_providers_verified=False, boot_mount_order_verified=False, flashable=False)
    return result


def checked(path,pin,sha):
    with path.open("rb") as f:
        raw=f.read(1024*1024+1)
    need(sha(raw)==pin,"wrong pinned input: "+path.name)
    return json.loads(raw)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("stock","candidate","closure","evidence"):
        p.add_argument("--"+k,required=True,type=Path)
    a=p.parse_args()
    C=runpy.run_path(str(HERE/"audit-preview01-gki-cohort.py"))
    A,S,sha=C["A"],C["S"],C["sha"]
    try:
        stock,_=S["intake"](a.stock)
        actual=S["unpack"](checked(a.candidate,CANDIDATE_PIN,sha))
        closure=checked(a.closure,CLOSURE_PIN,sha)
        need(actual["source"]==closure["source"]==SOURCE and actual["control"]==closure["control"]==CONTROL
             and actual["image_sha256"]==closure["image_sha256"] and closure["offline_exact_root_closure_passed"]
             and actual["verified_original_artifact"]==16477486912,"candidate or closure not from admitted run")
        with A["check_zip"](a.evidence,EVIDENCE_PIN) as z:
            symvers=A["get"](z,"Module.symvers")
            need(actual["module_symvers_sha256"]==sha(symvers) and
                 A["get"](z,"Image.sha256").decode().split()[0]==actual["image_sha256"],"candidate/link evidence mismatch")
            linked=A["kmi"].parse_symvers(symvers)
        order=set(closure["candidate_root_graph"]["dependency_first_order"])
        report=trace(stock,actual["modules"],linked,order,C)
        report.update(source=SOURCE,control=CONTROL,image_sha256=actual["image_sha256"],
                      module_symvers_sha256=sha(symvers),candidate_metadata_sha256=CANDIDATE_PIN,
                      closure_sha256=CLOSURE_PIN,stock_metadata_sha256=S["PIN"],evidence_sha256=EVIDENCE_PIN)
    except (OSError,ValueError,KeyError,TypeError,IndexError,EOFError,zipfile.BadZipFile) as e:
        p.exit(2,f"Rejected coexistence evidence: {e}\n")
    print(json.dumps(report,indent=2,sort_keys=True))
    return int(not report["scope_passed"])


if __name__=="__main__":
    raise SystemExit(main())
