#!/usr/bin/env python3
"""Trace added OEM vmlinux exports to exact staged optional module CRC imports."""
import argparse
from collections import defaultdict
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess

def load_sibling(name, file):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(file))
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

audit=load_sibling("oem_audit","audit-preview01-oem.py")
imports=load_sibling("modver_audit","audit-module-imports.py")

def query_kmod(flag, path, run=subprocess.run):
    filename = str(path.resolve())
    env = {**os.environ, "LC_ALL": "C"}
    result = run(["modprobe", flag, filename], capture_output=True, timeout=15, env=env)
    if result.returncode == 0:
        return result.stdout
    # kmod reports ENODATA for a perfectly valid consumer-only object. Accept
    # it only when independently parsed ELF metadata confirms no export table.
    if (flag == "--show-exports" and result.returncode == 1 and not result.stdout
            and result.stderr.strip().endswith(b": No data available")):
        sections = run(["readelf", "--section-headers", "--wide", filename],
                       check=True, capture_output=True, timeout=15, env=env)
        names = set(re.findall(rb"(?m)^\s*\[\s*[0-9]+\]\s+(\S+)\s+", sections.stdout))
        prefixes = (b"__ksymtab", b"___ksymtab", b"__kcrctab", b"___kcrctab",
                    b".rela___ksymtab", b".rel___ksymtab")
        if not sections.stderr and {b".symtab", b".strtab", b"__versions"} <= names and not any(
                n.startswith(prefixes) for n in names):
            return b""
    result.check_returncode()


def scan(module_dir, inventory, invoke):
    result={}
    for name, digests in sorted(inventory.items()):
        p=module_dir/name
        if Path(name).name!=name or not name.endswith(".ko") or p.is_symlink() or not p.is_file():
            raise ValueError("missing or invalid staged module: "+name)
        with p.open("rb") as f:
            content=f.read(32*1024*1024+1)
        if len(content)>32*1024*1024 or not audit.module_trailer(content):
            raise ValueError("invalid length or structural signature: "+name)
        if digests!=[hashlib.sha256(content).hexdigest()]:
            raise ValueError("module digest disagrees with staged inventory: "+name)
        required=imports.parse_imports(invoke("--show-modversions",p))
        provided=invoke("--show-exports",p)
        result[name]={"sha256":digests[0],"required":required,
                      "provided":imports.parse_imports(provided) if provided.strip() else {}}
    if not result:
        raise ValueError("empty staged module set")
    return result

def trace(before,after,modules):
    if not before or not after or not modules:
        raise ValueError("missing baseline, candidate or consumer evidence")
    extras={s:row for s,row in after.items() if s not in before}
    peers=defaultdict(list)
    for name,m in sorted(modules.items()):
        for sym,crc in m["provided"].items():
            peers[sym].append((name,crc))
    matched=defaultdict(list)
    failures=[]
    for name,m in sorted(modules.items()):
        for sym,need in sorted(m["required"].items()):
            row=after.get(sym)
            local=peers[sym]
            if need=="0x00000000" or any(crc=="0x00000000" for _,crc in local):
                why="zero_crc"
            elif row and row["owner"]=="vmlinux":
                why=("ambiguous_kernel_and_optional_provider" if local else
                     "crc_mismatch" if row["crc"]!=need else None)
                if not why and sym in extras:
                    matched[sym].append(name)
            elif len(local)>1:
                why="ambiguous_optional_providers"
            elif len(local)==1:
                source,crc=local[0]
                owner=Path(row["owner"]).name if row else None
                why=("self_provider" if source==name else "crc_mismatch" if crc!=need
                     else "link_table_disagrees" if row and (row["crc"]!=need or owner!=Path(source).stem)
                     else None)
            else:
                why="not_in_supplied_provider_set"
            if why:
                failures.append({"module":name,"symbol":sym,"crc":need,"issue":why})
    map_rows={}
    for s,row in sorted(extras.items()):
        map_rows[s]={"record":row,"exact_optional_imports":matched.get(s,[]),
                     "status":"traced_linked_vmlinux_crc" if matched.get(s) else "needs_explanation"}
    return {"scope":"offline module bytes and supplied export tables only",
            "existing_export_differences":audit.kmi.compare(before,after,sorted(before)),
            "added_export_trace":map_rows,"unresolved_module_imports":failures,
            "flashable":False,"target_firmware_abi_verified":False}

def explain_stock_pair(result, linked, stock_index, providers):
    # Recompute from the same parsed candidate table, never from a carried-over JSON pass.
    replay = load_sibling("stock_replay", "replay-pjz110-202-stock-abi.py")
    observed = replay.compare(stock_index, providers, linked)
    if not observed["offline_stock_import_screen_passed"]:
        raise ValueError("same-run stock ABI replay blocks added watermark exports")
    entries = result["added_export_trace"]
    pair = (
        (replay.HOOK, "stock_tracepoint_crc_exact", {
            "stock_consumers": observed["measured_stock_hook_consumers"],
        }),
        (replay.ITER, "generated_kleaf_traceiter_companion", {
            "scope": "generated KMI pair; no stock import asserted",
            "tracepoint": replay.HOOK,
        }),
    )
    for name, status, evidence in pair:
        if name not in entries or entries[name]["record"] != linked[name]:
            raise ValueError("stock pair not present as exact distinct new linked rows")
        entries[name].update(status=status, stock_pair_evidence=evidence)
    result["stock_scope"] = observed["stock_target"]
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("baseline","candidate","module-dir","inventory","lock"):
        p.add_argument("--"+arg,type=Path,required=True)
    p.add_argument("--stock-pjz110-202", type=Path, help="Optional pinned private stock manifest for exact .202 pair")
    a=p.parse_args()
    try:
        spec=json.loads(a.lock.read_text())
        inventory=json.loads(a.inventory.read_text())
        required=spec["required_new_modules"]
        if {Path(x).name for x in required}!=inventory.keys() or len(required)!=len(inventory):
            raise ValueError("staged inventory does not match required source lock")
        modules=scan(a.module_dir,inventory,query_kmod)
        before=audit.kmi.parse_symvers(a.baseline.read_bytes())
        after=audit.kmi.parse_symvers(a.candidate.read_bytes())
        result=trace(before,after,modules)
        if a.stock_pjz110_202:
            stock = load_sibling("stock_replay_intake", "replay-pjz110-202-stock-abi.py")
            explain_stock_pair(result, after, *stock.intake(a.stock_pjz110_202))
        result["module_sha256"]={name:mod["sha256"] for name,mod in modules.items()}
        result["symvers_sha256"]={"baseline":hashlib.sha256(a.baseline.read_bytes()).hexdigest(),
                                  "candidate":hashlib.sha256(a.candidate.read_bytes()).hexdigest()}
    except (ValueError,OSError,KeyError,IndexError,TypeError,EOFError,subprocess.SubprocessError) as e:
        p.exit(2,f"malformed or unavailable trace input: {e}\n")
    print(json.dumps(result,sort_keys=True,indent=2))
    incomplete=(result["existing_export_differences"] or result["unresolved_module_imports"] or
                any(x["status"]=="needs_explanation" for x in result["added_export_trace"].values()))
    raise SystemExit(int(bool(incomplete)))

if __name__=="__main__":
    main()
