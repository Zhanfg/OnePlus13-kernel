#!/usr/bin/env python3
"""Check the two exact default-off Common Kconfig results before paired OEM CI."""
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"preflight"))
from runner import read_config

EXPERIMENT = re.compile(r"CONFIG_(?:ZRAM_CHARON_\w+|CHARON_\w+|CRYPTO_LZ4KD|CRYPTO_ZSTD_PAGE|LZ4KD(?:_\w+)?)\Z")
REQUIRED = {"CONFIG_ARM64_4K_PAGES":"y","CONFIG_ZRAM":"m","CONFIG_ZRAM_DEF_COMP_LZ4":"y",
            "CONFIG_ZRAM_DEF_COMP":'"lz4"',"CONFIG_MODVERSIONS":"y","CONFIG_MODULE_SIG":"y",
            "CONFIG_MODULE_SIG_PROTECT":"y","CONFIG_MODULE_SIG_ALL":"y","CONFIG_SECURITY_SELINUX":"y"}


def run(before, after):
    changes, disabled, problems = {}, [], []
    for name,value in REQUIRED.items():
        if before.get(name)!=value or after.get(name)!=value:
            problems.append([name,"required_stock_setting",value,before.get(name),after.get(name)])
    for name in sorted(before.keys()|after.keys()):
        old,new=before.get(name),after.get(name)
        experimental=bool(EXPERIMENT.fullmatch(name))
        if experimental and (before.get(name,"n")!="n" or after.get(name,"n")!="n"):
            problems.append([name,"experimental_setting_active",old,new])
        if old is None and new=="n" and experimental:
            disabled.append(name)
        elif old!=new:
            changes[name]=[old,new]
    if not disabled:
        problems.append(["missing_candidate_config_markers","no_new_default_off_symbols"])
    return {"differences":changes,"new_disabled_settings":disabled,"problems":problems,
            "common_kconfig_passed":not(changes or problems),"target_oem_kmi_verified":False,
            "kernel_compiled":False,"flashable":False}


def main():
    b,b_rt,c,c_rt=map(Path,sys.argv[1:])
    report=run(read_config(b),read_config(c))
    mismatches=[name for name,a,d in (("baseline",b,b_rt),("candidate",c,c_rt)) if read_config(a)!=read_config(d)]
    report["roundtrip_mismatches"]=mismatches
    report["common_kconfig_passed"] &= not mismatches
    report["config_sha256"]={name:hashlib.sha256(p.read_bytes()).hexdigest()
                             for name,p in (("baseline",b),("candidate",c))}
    print(json.dumps(report,sort_keys=True,indent=2))
    return int(not report["common_kconfig_passed"])


if __name__=="__main__":
    raise SystemExit(main())
