#!/usr/bin/env python3
"""Audit exact same-run GKI module closure for stock PJZ110 .202 normal boot."""
import argparse
import hashlib
import json
import re
import runpy
from pathlib import Path, PurePosixPath
import zipfile

HERE = Path(__file__).parent
A = runpy.run_path(str(HERE / "audit-preview01-oem.py"))
S = runpy.run_path(str(HERE / "replay-pjz110-202-stock-abi.py"))
NAME = re.compile(r"[A-Za-z0-9_.-]+[.]ko\Z")
INDEX = re.compile(r"modules[.](?:load(?:[.][A-Za-z0-9_-]+)?|dep|softdep|alias|builtin|options|blocklist)\Z")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def path_name(value):
    # Relative depmod paths and partition-absolute load paths both use exact
    # basename identity in this flattened tree. Never alias hyphen/underscore.
    require(value and not any(c.isspace() for c in value) and "\\" not in value,
            "invalid module path token")
    path = PurePosixPath(value)
    require(".." not in path.parts and NAME.fullmatch(path.name), "invalid module name or traversal")
    return path.name


def roots(text):
    result=[]
    for row in text.splitlines():
        row=row.split("#",1)[0].strip()
        if row:
            name=path_name(row)
            require(name not in result, "duplicate load root: " + name)
            result.append(name)
    return result


def dep_graph(text):
    direct={}
    for row in text.splitlines():
        if not row.strip():
            continue
        key,sep,values=row.partition(":")
        require(sep and ":" not in values, "invalid modules.dep record")
        name=path_name(key.strip())
        require(name not in direct, "duplicate exact dep row: " + name)
        deps=[path_name(x) for x in values.split()]
        require(len(set(deps))==len(deps), "duplicate dependency for " + name)
        direct[name]=deps
    return direct


def select_stock_roots(stock):
    p=stock["partitions"]["system_dlkm"]
    x=[v for k,v in p["load_indexes"].items() if PurePosixPath(k).name=="modules.load"]
    require(len(x)==1 and sha(x[0]["text"].encode())==x[0]["sha256"], "stock normal load index not exact")
    normal=roots(x[0]["text"])
    inventory={PurePosixPath(k).name for k in p["modules"]}
    require(len(inventory)==len(p["modules"]) and set(normal)<=inventory, "stock roots not tied to exact system modules")
    return normal


def closure(installed, root_order, direct, builtin=None):
    builtin=builtin or set()
    solved=set()
    gray=set()
    issues=[]
    order=[]
    def visit(name, requester, depth=0):
        if depth>192:
            issues.append([requester,name,"dependency_depth_exceeded"])
            return
        if name in builtin and name not in installed:
            return
        if name not in installed:
            issues.append([requester,name,"exact_module_missing"])
            return
        if name in gray:
            issues.append([requester,name,"cycle"])
            return
        if name in solved:
            return
        if name not in direct:
            issues.append([requester,name,"exact_dep_row_missing"])
            return
        gray.add(name)
        for peer in direct[name]:
            visit(peer,name,depth+1)
        gray.remove(name)
        solved.add(name)
        order.append(name)
    for name in root_order:
        visit(name,"load_root")
    return {"errors":issues,"dependency_first_order":order,"used_builtins":sorted(set(root_order)&builtin)}


def audit(stock, modules, indexes, builtins):
    stock_roots=select_stock_roots(stock)
    deps=dep_graph(indexes.get("modules.dep",""))
    candidate=roots(indexes.get("modules.load",""))
    installed=set(modules)
    normalized={}
    for m in sorted(installed):
        normalized.setdefault(m.replace("-","_"),[]).append(m)
    colliding=[x for x in normalized.values() if len(x)>1]
    stock_graph=closure(installed,stock_roots,deps,builtins)
    candidate_graph=closure(installed,candidate,deps,builtins)
    # A file being present does not prove the candidate's load list reaches it.
    selected=set(candidate_graph["dependency_first_order"]) | (set(candidate)&builtins)
    not_reached=sorted(set(stock_roots)-selected-builtins)
    required={"bluetooth.ko","rtl8150.ko","9pnet_fd.ko"}
    require(required<=set(stock_roots), "expected exact stock regression roots missing from pinned inventory")
    absent_indexes=sorted(k for k in ("modules.dep","modules.load") if not indexes.get(k))
    return {"stock_normal_roots":stock_roots,"candidate_normal_roots":candidate,
            "stock_root_graph":stock_graph,
            "candidate_root_graph":candidate_graph,"stock_not_reached_by_candidate_index":not_reached,
            "builtins_available_for_stock_roots":sorted(set(stock_roots)&builtins-installed),
            "required_stock_regressions":{m:{"packaged":m in installed,"reached_by_candidate":m in selected,
                                            "builtin":m in builtins} for m in sorted(required)},
            "exact_filename_collisions":colliding,"missing_indexes":absent_indexes,
            "offline_exact_root_closure_passed":not (
                colliding or absent_indexes or not candidate or stock_graph["errors"] or
                candidate_graph["errors"] or not_reached),
            "full_symbol_abi_verified":False,"cryptographic_signature_verified":False,
            "device_trust_verified":False,"flashable":False}


def load_cohort(z):
    get=A["get"]
    manifest=json.loads(get(z,"gki-cohort/inventory.json"))
    require(manifest["flashable"] is False, "unexpected cohort manifest")
    maps=(manifest["modules"],manifest["indexes"])
    require(0 < len(maps[0]) and sum(map(len,maps))<=1024, "empty or excessive cohort")
    total=0
    indexes={}
    expected={"gki-cohort/inventory.json","gki-cohort/DO_NOT_FLASH.txt"}
    for group,is_module in zip(maps,(True,False)):
        folder="modules" if is_module else "indexes"
        for name,entry in sorted(group.items()):
            require((NAME if is_module else INDEX).fullmatch(name) and
                    name==PurePosixPath(entry["source_path"]).name and
                    ".." not in PurePosixPath(entry["source_path"]).parts,"invalid cohort member identity")
            path=f"gki-cohort/{folder}/{name}"
            expected.add(path)
            matches=[i for i in z.infolist() if i.filename==path]
            require(len(matches)==1,"missing or duplicate archive member: " + path)
            size=matches[0].file_size
            require(entry["bytes"]==size and (0<size<=32*1024*1024 if is_module else 0<=size<=8*1024*1024),
                    "bad member limit: " + path)
            total+=size
            require(total<=128*1024*1024,"cohort byte limit exceeded")
            data=z.read(matches[0])
            require(sha(data)==entry["sha256"],"cohort digest mismatch: " + path)
            if is_module:
                require(data[:6]==b"\x7fELF\x02\x01" and data[16:20]==b"\x01\x00\xb7\x00"
                        and A["module_trailer"](data),"cohort ELF/signature trailer invalid: " + path)
            else:
                require(b"\0" not in data,"invalid depmod text in " + path)
                indexes[name]=data.decode("utf-8","strict")
    require(total==manifest["total_bytes"],"cohort manifest byte count mismatch")
    actual=[i.filename for i in z.infolist() if i.filename.startswith("gki-cohort/") and not i.is_dir()]
    require(len(actual)==len(expected) and set(actual)==expected,"unlisted, duplicated or missing cohort member")
    return manifest,indexes


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for a in ("stock","bundle","evidence"):
        p.add_argument("--"+a,type=Path,required=True)
    for a in ("bundle-sha","evidence-sha","source","control"):
        p.add_argument("--"+a,required=True)
    args=p.parse_args()
    get=A["get"]
    try:
        stock,_=S["intake"](args.stock)
        with A["check_zip"](args.bundle,args.bundle_sha) as z, A["check_zip"](args.evidence,args.evidence_sha) as e:
            lock=get(z,"preview-source-lock.json")
            source=get(e,"common.sha").decode().strip()
            require(lock==get(e,"preview-source-lock.json") and
                    source==args.source==json.loads(lock)["source"]["sha"] and
                    get(e,"common.tree").decode().strip()==json.loads(lock)["source"]["tree"] and
                    get(e,"control.sha").decode().strip()==args.control,"cohort source, tree or control mismatch")
            image_sha=sha(get(z,"Image"))
            require(image_sha==get(e,"Image.sha256").decode().split()[0],"cohort Image hash mismatch")
            mf, indexes=load_cohort(z)
            require(get(z,"gki-cohort/inventory.json")==get(e,"preview-gki-cohort.json"),
                    "cohort inventory not from same-run evidence")
            bi=set()
            for arc,slot in ((e,"modules.builtin"),(z,"gki-cohort/indexes/modules.builtin")):
                if slot in arc.namelist():
                    data = indexes.get("modules.builtin","") if arc is z else get(arc,slot).decode()
                    bi.update(roots(data))
        result=audit(stock,mf["modules"],indexes,bi)
        result.update(image_sha256=image_sha,source=source,control=args.control,
                      bundle_sha256=args.bundle_sha,evidence_sha256=args.evidence_sha)
    except (ValueError,OSError,KeyError,IndexError,TypeError,EOFError,zipfile.BadZipFile) as e:
        p.exit(2,f"Rejected cohort evidence: {e}\n")
    print(json.dumps(result,indent=2,sort_keys=True))
    return int(not result["offline_exact_root_closure_passed"])


if __name__=="__main__":
    raise SystemExit(main())
