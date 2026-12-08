import json, pathlib, sys
p=pathlib.Path(sys.argv[1])
def symbols(d):
    f=d/"Module.symvers"
    rows={}
    for l in f.read_text().splitlines():
        a=l.split()
        if len(a)<4:raise ValueError(l)
        if a[1] in rows:raise ValueError("duplicate "+a[1])
        rows[a[1]]=(a[0],*a[2:])
    return rows
def config(d):
    return {l for l in (d/"final.config").read_text().splitlines() if l.startswith(("CONFIG_","# CONFIG_")) and not l.startswith(("CONFIG_CC_VERSION_TEXT=","CONFIG_CLANG_VERSION=","CONFIG_AS_VERSION=","CONFIG_LLD_VERSION="))}
a=p/"abi-clang18-evidence"; ref=symbols(a); cfg=config(a)
out={}
for name in ("clang19","clang20","clang20-annotation"):
    d=p/("abi-"+name+"-evidence")
    if not (d/"Module.symvers").exists():
        out[name]={"state":"missing evidence"};continue
    s=symbols(d); shared=ref.keys()&s.keys()
    out[name]={"symbols":len(s),"common":len(shared),"added":sorted(s.keys()-ref.keys()),"removed":sorted(ref.keys()-s.keys()),"crc_changes":[{"symbol":k,"reference":ref[k][0],"candidate":s[k][0]} for k in sorted(shared) if ref[k][0]!=s[k][0]],"other_symbol_changes":[k for k in sorted(shared) if ref[k][1:]!=s[k][1:]],"config_added":sorted(config(d)-cfg),"config_removed":sorted(cfg-config(d))}
    out[name]["layout_reports_present"]=(d/"layout.txt").exists() and (a/"layout.txt").exists()
    out[name]["layout_text_equal"]=(d/"layout.txt").read_text()==(a/"layout.txt").read_text() if out[name]["layout_reports_present"] else None
    out[name]["state"]="review_required"
print(json.dumps(out,indent=2))
