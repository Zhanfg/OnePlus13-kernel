#!/usr/bin/env python3
"""Fail closed on changes outside the three approved configuration batches."""
import json, pathlib, re, sys
root=pathlib.Path(sys.argv[1])
base=root/"abi-clang18-evidence"
def config(p):
    d={}
    for l in p.read_text().splitlines():
        m=re.fullmatch(r"(CONFIG_[A-Za-z0-9_]+)=(.+)",l)
        if m:
            k,v=m.groups()
            if k in d:raise ValueError("duplicate config "+k)
            if v!="n":d[k]=v
    return d
def exports(p):
    d={}
    for l in p.read_text().splitlines():
        a=l.split()
        if len(a)<4 or a[1] in d:raise ValueError("invalid export: "+l)
        d[a[1]]=tuple(a)
    return d
def modules(p):
    return set(p.read_text().splitlines())
b=config(base/"final.config"); s=exports(base/"Module.symvers")
assert len(s)==16923
required={"CONFIG_ARM64_4K_PAGES":"y","CONFIG_ZRAM":"m","CONFIG_ZSMALLOC":"m","CONFIG_ZRAM_WRITEBACK":"y","CONFIG_ZRAM_MULTI_COMP":"y","CONFIG_CRYPTO_LZ4":"y","CONFIG_CRYPTO_ZSTD":"y","CONFIG_MEMCG":"y","CONFIG_LRU_GEN":"y","CONFIG_DAMON":"y","CONFIG_OVERLAY_FS":"y","CONFIG_NAMESPACES":"y","CONFIG_TMPFS":"y","CONFIG_TCP_CONG_BBR":"y","CONFIG_TCP_CONG_CUBIC":"y","CONFIG_DEFAULT_TCP_CONG":'"cubic"',"CONFIG_NET_SCH_FQ":"y","CONFIG_NET_SCH_FQ_CODEL":"y","CONFIG_MQ_IOSCHED_ADIOS":"m","CONFIG_MQ_IOSCHED_DEADLINE":"y","CONFIG_MQ_IOSCHED_KYBER":"y","CONFIG_IOSCHED_BFQ":"y","CONFIG_MODVERSIONS":"y","CONFIG_CFI_CLANG":"y","CONFIG_MODULE_SIG":"y","CONFIG_MODULE_SIG_ALL":"y","CONFIG_MODULE_SIG_PROTECT":"y","CONFIG_SECURITY_SELINUX":"y","CONFIG_HARDENED_USERCOPY":"y"}
required.update({"CONFIG_F2FS_FS_"+x:"y" for x in ("COMPRESSION","LZO","LZORLE","LZ4","LZ4HC","ZSTD")})
for k,v in required.items():assert b.get(k)==v,(k,b.get(k),v)
delta={"CONFIG_ZRAM_DEF_COMP_LZORLE":None,"CONFIG_ZRAM_DEF_COMP_LZ4":"y","CONFIG_ZRAM_DEF_COMP":'"lz4"'}
pie={"pie_drop_early":"0xbefbc581","pie_process_dequeue":"0x656ebcec","pie_calculate_probability":"0x6ce9b467"}
report={}
for i in range(1,4):
    n=f"batch{i:02d}"; d=root/(n+"-evidence")
    expected=dict(b)
    for k,v in delta.items():
        if v is None:expected.pop(k,None)
        else:expected[k]=v
    if i>=2:expected.update(CONFIG_TMPFS_POSIX_ACL="y",CONFIG_TMPFS_XATTR="y")
    if i>=3:expected.update(CONFIG_NET_SCH_CAKE="m",CONFIG_NET_SCH_PIE="m")
    a=config(d/"image.config"); raw=config(d/"final.config")
    diff={k:{"expected":expected.get(k),"actual":a.get(k)} for k in sorted(a.keys()|expected.keys()) if a.get(k)!=expected.get(k)}
    c=exports(d/"Module.symvers"); added=c.keys()-s.keys()
    removed=s.keys()-c.keys(); changed={k for k in c.keys()&s.keys() if c[k]!=s[k]}
    expected_added=set(pie) if i>=3 else set()
    extra_ok=added==expected_added and all(c[k]==(pie[k],k,"net/sched/sch_pie","EXPORT_SYMBOL_GPL") for k in added if k in pie)
    mod_delta=modules(d/"modules.order")-modules(base/"modules.order")
    mod_removed=modules(base/"modules.order")-modules(d/"modules.order")
    expected_modules={"net/sched/sch_cake.o","net/sched/sch_pie.o"} if i>=3 else set()
    builtin=(d/"modules.builtin").read_bytes()==(base/"modules.builtin").read_bytes()
    report[n]={"config_delta_unexpected":diff,"embedded_config_equal":a==raw,"exports":len(c),"missing":sorted(removed),"changed":sorted(changed),"new":sorted(added),"new_exports_correct":extra_ok,"module_additions":sorted(mod_delta),"module_removals":sorted(mod_removed),"builtin_equal":builtin}
    report[n]["pass"]=not diff and a==raw and not removed and not changed and extra_ok and mod_delta==expected_modules and not mod_removed and builtin
print(json.dumps(report,indent=2))
if not all(r["pass"] for r in report.values()):sys.exit("batch gate rejected")
