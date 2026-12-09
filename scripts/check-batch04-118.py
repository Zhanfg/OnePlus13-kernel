#!/usr/bin/env python3
"""Strict comparison against previously validated Batch 03. No CRC rewriting."""
import pathlib,sys,json,hashlib,re
a,b=map(pathlib.Path,sys.argv[1:3])
pins={"Module.symvers":"00888f05aff216405adeb6ca9e3f1c5a20ea6f2bce5612d0fec01669b2979a29","final.config":"fc0b6f6d0d29bb60866fe7e7ebe7dba6c17f8e280cb495ff6043987e47628eb3","modules.order":"8e5c4e5dbdd3e273eeaab8226ae0c401e12648e37b0472f3db11dc90f2c71806","modules.builtin":"225674493abbe333619a21beb41dd3585979511ac846151afa4e0245e2ab5309"}
for p,h in pins.items():assert hashlib.sha256((a/p).read_bytes()).hexdigest()==h,p
def cfg(p):return dict(re.findall(r"^(CONFIG_[A-Z0-9_]+)=(.+)$",p.read_text(),re.M))
def sym(p):
 out={}
 for l in p.read_text().splitlines():
  t=l.split();assert len(t)>=4 and t[1] not in out,l
  out[t[1]]=t
 return out
required={'CONFIG_TCP_CONG_BRUTAL': 'm', 'CONFIG_NETFILTER_XT_SET': 'm', 'CONFIG_IP_SET': 'm', 'CONFIG_IP_SET_HASH_IP': 'm', 'CONFIG_IP_SET_HASH_NET': 'm', 'CONFIG_IP6_NF_NAT': 'm', 'CONFIG_NET_SCH_FQ_PIE': 'm', 'CONFIG_NTFS3_FS': 'm', 'CONFIG_NTFS3_LZX_XPRESS': 'y', 'CONFIG_NTFS3_FS_POSIX_ACL': 'y'}
expected=cfg(a/"final.config")|required|{"CONFIG_IP_SET_MAX":"256"}
actual=cfg(b/"final.config")
diff={k:[expected.get(k),actual.get(k)] for k in sorted(expected.keys()|actual.keys()) if expected.get(k)!=actual.get(k)}
old,new=sym(a/"Module.symvers"),sym(b/"Module.symvers")
missing=sorted(old.keys()-new.keys());changed=sorted(k for k in old.keys()&new.keys() if old[k]!=new[k])
added={k:new[k] for k in sorted(new.keys()-old.keys())}
mods={"net/ipv4/tcp_brutal","net/netfilter/ipset/ip_set","net/netfilter/ipset/ip_set_hash_ip","net/netfilter/ipset/ip_set_hash_net","net/netfilter/xt_set","net/ipv6/netfilter/ip6table_nat","net/sched/sch_fq_pie","fs/ntfs3/ntfs3"}
unexpected_exports={k:v for k,v in added.items() if v[2] not in mods}
mo=lambda d:set((d/"modules.order").read_text().splitlines())
extra=mo(b)-mo(a);removed=mo(a)-mo(b)
builtins=(a/"modules.builtin").read_bytes()==(b/"modules.builtin").read_bytes()
embedded=actual==cfg(b/"image.config")
report={"old_exports":len(old),"new_exports":len(new),"missing":missing,"changed":changed,"added":added,"unexpected_exports":unexpected_exports,"config_delta":diff,"module_additions":sorted(extra),"module_removals":sorted(removed),"builtins_equal":builtins,"embedded_equal":embedded}
report["pass"]=len(old)==16926 and not (missing or changed or unexpected_exports or diff or removed) and extra=={m+".o" for m in mods} and builtins and embedded
print(json.dumps(report,indent=2))
if not report["pass"]:sys.exit("Batch 04 review required")
