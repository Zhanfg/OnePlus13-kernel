#!/usr/bin/env python3
"""Bounded evidence and guarded flat-table comparison for the OEM memory build."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"preflight"))
from runner import read_config
import runpy
compare=runpy.run_path(str(Path(__file__).with_name("check-memory-oem-kconfig.py")))["run"]
parse=runpy.run_path(str(Path(__file__).with_name("compare-kmi-symbols.py")))["parse_symvers"]
BASE_SHA="4417fb56ffec90593b653f63a574dccaae313613f259a0ce59600cfebd55a9a8"
LIMIT=16*1024*1024


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def read(p):
    with p.open("rb") as f:
        b=f.read(LIMIT+1)
    need(0<len(b)<=LIMIT,"unavailable/oversized file: "+p.name)
    return b


def sha(data):
    return hashlib.sha256(data).hexdigest()


def scope(kernel,e):
    reports={}
    for key,label in {"common":"common/kernel_aarch64","msm":"msm-kernel/sun_perf"}.items():
        paths=sorted(kernel.glob(f"bazel-out/*/bin/{label}/Module.symvers"))
        need(len(paths)<=32,"too many matching target tables")
        digest={}
        for p in paths:
            if p.is_file():
                try:
                    data=read(p)
                    parse(data)
                except (ValueError,OSError):
                    continue
                digest[sha(data)]=data
        report=dict(label="//"+label.replace("/",":",1), matching_output_paths=len(paths),
                    distinct_parseable_tables=len(digest), capture_scope="label-scoped path inventory, no Bazel configuration claim")
        if len(digest)==1:
            (h,data),=digest.items()
            (e/f"{key}-4k.Module.symvers").write_bytes(data)
            report["retained_sha256"]=h
        reports[key]=report
    (e/"scoped-link-table-inventory.json").write_text(json.dumps(reports,sort_keys=True,indent=2)+"\n")
    return reports


def module_paths(data):
    rows={}
    for line in data.decode().splitlines():
        m=re.fullmatch(r"([a-f0-9]{64})  (\./[^\\\s]+[.]ko)",line)
        need(m and ".." not in PurePosixPath(m[2]).parts and m[2] not in rows,"invalid module inventory")
        rows[m[2]]=m[1]
    need(rows,"empty exact module list")
    return set(rows)


def compare_full(kernel,e,archive):
    with archive.open("rb") as f:
        need(hashlib.file_digest(f,"sha256").hexdigest()==BASE_SHA,"wrong original OEM baseline artifact")
    scoped=scope(kernel,e)
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory() as t:
        def old(name):
            i=[m for m in z.infolist() if m.filename==name]
            need(len(i)==1 and 0<i[0].file_size<=LIMIT,"missing/ambiguous baseline file: "+name)
            return z.read(i[0])
        need(old("common.sha").decode().strip()=="6f1ecdf646e9e19361ef399fe72b3c6805fea82d","wrong baseline source")
        need(old("control.sha").decode().strip()=="7b6c18d6f2e4c8bf84c7b28f60c4fe1517b03e09","wrong baseline control")
        need((e/"common.sha").read_text().strip()=="b8fbf979b7b128513c86a113959be440e10c33d3","wrong candidate source")
        config=Path(t)/"final.config"
        config.write_bytes(old("final.config"))
        result=compare(read_config(config),read_config(e/"final.config"))
        old_table,new_table=old("Module.symvers"),read(e/"Module.symvers")
        a,b=parse(old_table),parse(new_table)
        changed=sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k))
        zero=[k for k,r in b.items() if r["crc"]=="0x00000000"]
        ba,ca=module_paths(old("dist-module-sha256.txt")),module_paths(read(e/"dist-module-sha256.txt"))
        indexes=[name for name in ("modules.builtin","modules.load") if old(name)!=read(e/name)]
        passed=result["common_kconfig_passed"] and not (changed or zero or ba!=ca or indexes)
        return {"baseline_config_sha256":sha(config.read_bytes()),"candidate_config_sha256":sha(read(e/"final.config")),
                "effective_oem_config":{k:v for k,v in result.items() if k in ("differences","new_disabled_settings","problems")},
                "flat_module_symvers_sha256":[sha(old_table),sha(new_table)],
                "flat_export_counts":[len(a),len(b)],"flat_changed_symbols":changed,"zero_crc":zero,
                "added_module_paths":sorted(ca-ba),"removed_module_paths":sorted(ba-ca),"changed_indexes":indexes,
                "module_comparison_scope":"path inventory; independent builds use different signing keys",
                "captured_candidate_scoped_tables":scoped,
                "baseline_present_scoped_link_tables":False,"independent_target_tables_compared":False,
                "effective_oem_baseline_and_flat_crc_passed":passed,
                "full_target_oem_kmi_verified":False,"flashable":False}


if __name__=="__main__":
    try:
        out=compare_full(*map(Path,sys.argv[1:]))
    except (ValueError,OSError,KeyError,IndexError,zipfile.BadZipFile) as err:
        raise SystemExit("Rejected paired OEM ABI evidence: "+str(err)) from err
    print(json.dumps(out,sort_keys=True,indent=2))
    raise SystemExit(int(not out["effective_oem_baseline_and_flat_crc_passed"]))
