import json,pathlib,re,statistics,sys
p=pathlib.Path(sys.argv[1])
def item(n):
    t=(p/(n+"-time.txt")).read_text()
    s=re.search(r"Elapsed .*?: ([0-9:.]+)",t).group(1)
    parts=[float(x) for x in s.split(":")]
    elapsed=sum(x*60**i for i,x in enumerate(reversed(parts)))
    def cfg(f):
        return {l for l in f.read_text().splitlines() if l.startswith(("CONFIG_","# CONFIG_")) and not l.startswith(("CONFIG_CC_VERSION_TEXT=","CONFIG_CLANG_VERSION=","CONFIG_AS_VERSION=","CONFIG_LLD_VERSION="))}
    def sym(f):
        return sorted(tuple(l.split()[:5]) for l in f.read_text().splitlines() if l.strip())
    return elapsed,int((p/(n+"-image.bytes")).read_text()),cfg(p/(n+"-image.config")),sym(p/(n+".symvers"))
names=["control-1","optimized-1","optimized-2","control-2"]
r={n:item(n) for n in names}
a=r["control-1"]; checks={n:{"config_equal":v[2]==a[2],"symvers_equal":v[3]==a[3]} for n,v in r.items()}
control=statistics.mean(r[n][0] for n in ("control-1","control-2"))
optimized=statistics.mean(r[n][0] for n in ("optimized-1","optimized-2"))
report={"trials":{n:{"seconds":v[0],"image_bytes":v[1],**checks[n]} for n,v in r.items()},"control_mean_seconds":control,"optimized_mean_seconds":optimized,"reduction_pct":100*(control-optimized)/control,"gate":all(x["config_equal"] and x["symvers_equal"] for x in checks.values()),"device_validated":False}
print(json.dumps(report,indent=2))
if not report["gate"]:sys.exit("Config or vmlinux symbol difference; do not promote")
