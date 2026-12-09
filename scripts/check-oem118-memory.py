import sys
from pathlib import Path
p,profile=sys.argv[1:]
c={}
for line in Path(p).read_text().splitlines():
 if line.startswith("CONFIG_") and "=" in line:
  k,v=line.split("=",1); c[k]=v
required={"CONFIG_ARM64_4K_PAGES":"y","CONFIG_ZRAM":"m","CONFIG_ZSMALLOC":"m","CONFIG_ZRAM_WRITEBACK":"y","CONFIG_ZRAM_MULTI_COMP":"y","CONFIG_CRYPTO_LZ4":"y","CONFIG_CRYPTO_ZSTD":"y","CONFIG_MEMCG":"y","CONFIG_LRU_GEN":"y","CONFIG_DAMON":"y"}
if profile=="memory-lz4": required["CONFIG_ZRAM_DEF_COMP_LZ4"]="y"; required["CONFIG_ZRAM_DEF_COMP"]='"lz4"'
for k,v in required.items():
 print(k,c.get(k,"absent"),"expected",v)
missing=[k for k,v in required.items() if c.get(k)!=v]
if missing: raise SystemExit("Final configuration mismatch: "+", ".join(missing))
