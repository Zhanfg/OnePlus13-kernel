#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
w="$1"; e="$2"
mkdir -p "$w" "$e"
# Parse immutable metadata; do not source an executable configuration file.
mapfile -t pin < <(python3 - "$root/sources/common-118.json" <<'PYLOCK'
import json,re,sys
d=json.load(open(sys.argv[1])); s=d["source"]; t=d["toolchain"]
assert s["repository"]=="Zhanfg/Charon"
assert re.fullmatch("[0-9a-f]{40}",s["commit"])
assert re.fullmatch("[0-9a-f]{40}",s["tree"])
assert t["base_url"]=="https://github.com/cctv18/oneplus_sm8650_toolchain/releases/download/LLVM-Clang18-r510928"
print(s["commit"]); print(s["tree"]); print(t["base_url"])
for name in ("clang-r510928.zip","build-tools.zip"):
 h=t["assets"][name]; assert re.fullmatch("[0-9a-f]{64}",h); print(h)
PYLOCK
)
test "${#pin[@]}" = 5
sha="${pin[0]}"; base="${pin[2]}"
printf '%s\n' "$sha" > "$e/common.sha"
printf '%s\n' "${pin[1]}" > "$e/common-tree.expected"
cp "$root/sources/common-118.json" "$e/source-lock.json"
# Wait for every download so an early failure cannot leave background workers.
curl -fLsS --retry 3 --proto '=https' "https://codeload.github.com/Zhanfg/Charon/tar.gz/$sha" -o "$w/common.tar.gz" > "$e/common-download.log" 2>&1 & p1=$!
aria2c --console-log-level=warn --summary-interval=0 -x 16 -s 16 -k 1M -d "$w" -o clang.zip "$base/clang-r510928.zip" > "$e/clang-download.log" 2>&1 & p2=$!
aria2c --console-log-level=warn --summary-interval=0 -x 16 -s 16 -k 1M -d "$w" -o tools.zip "$base/build-tools.zip" > "$e/tools-download.log" 2>&1 & p3=$!
failed=0
for pid in "$p1" "$p2" "$p3"; do wait "$pid" || failed=1; done
test "$failed" = 0
(cd "$w"; printf '%s  %s\n' "${pin[3]}" clang.zip "${pin[4]}" tools.zip | sha256sum -c; sha256sum common.tar.gz clang.zip tools.zip) > "$e/download.sha256"
mkdir -p "$w/common" "$w/clang18" "$w/build-tools"
tar -xzf "$w/common.tar.gz" --strip-components=1 -C "$w/common"
python3 - "$root/sources/common-118.json" "$w/common" <<'PYVERIFY' | tee "$e/source-blobs.txt"
import json,hashlib,sys,pathlib
d=json.load(open(sys.argv[1])); p=pathlib.Path(sys.argv[2])
for name,expected in d["source"]["critical_blobs"].items():
 data=(p/name).read_bytes()
 actual=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
 print(name,actual,expected)
 if actual!=expected:raise SystemExit("source blob mismatch: "+name)
PYVERIFY
unzip -q "$w/clang.zip" -d "$w/clang18"
unzip -q "$w/tools.zip" -d "$w"
rm "$w/common.tar.gz" "$w/clang.zip" "$w/tools.zip"
