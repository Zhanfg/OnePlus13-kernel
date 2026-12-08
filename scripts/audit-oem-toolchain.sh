#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
e="$root/toolchain-evidence"
mkdir -p "$e"
python3 - "$root/manifests/oem-118-pinned.xml" "$root/tooling/oem-toolchain.json" "$e" <<'PY'
import json,sys,xml.etree.ElementTree as E,pathlib
m,lock,out=sys.argv[1:]
d=json.load(open(lock)); root=E.parse(m).getroot(); rem={x.get("name"):x.get("fetch") for x in root.findall("remote")}
for x in d["projects"]:
 p=next(p for p in root.findall("project") if p.get("path")==x["path"])
 assert p.get("revision")==x["commit"]
 assert rem[p.get("remote")]+"/"+p.get("name")==x["url"]
print("OEM toolchain manifest pins verified")
pathlib.Path(out,"manifest-validation.txt").write_text("OEM toolchain manifest pins verified\n")
PY
# No binary redistribution or change to current compiler provider.
# Check whether the public source refs are reachable from CI; absence of reachability is recorded as a failure.
python3 - "$root/tooling/oem-toolchain.json" <<'PY' > "$e/projects.tsv"
import json,sys
for p in json.load(open(sys.argv[1]))["projects"]:
 print(p["url"],p["commit"],p["branch"],sep="\t")
PY
failed=0
while IFS=$'\t' read -r url sha branch; do
 printf '%s\t%s\n' "$url" "$sha" | tee -a "$e/reachability.log"
 # The branch tip may differ; the manifest commit is authoritative. Reachability != verification of the exact blob.
 GIT_TERMINAL_PROMPT=0 timeout 40 git ls-remote --exit-code "$url" "$branch" >> "$e/reachability.log" 2>&1 || failed=1
done < "$e/projects.tsv"
test "$failed" = 0
