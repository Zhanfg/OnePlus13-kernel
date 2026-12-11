#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
e="$root/evidence"
w="$root/memory-oem-work"
mkdir -p "$w" "$e"
lock="$root/sources/common-118-memory-oem-candidate.json"
git -C "$root" rev-parse HEAD > "$e/control.sha"
CHARON_BATCH=memory-oem-candidate CHARON_CLANG_MAJOR=18 bash "$root/scripts/prepare-fast-118.sh" "$w" "$e"
base="$(python3 - "$lock" <<'PY'
import json,re,sys
base=json.load(open(sys.argv[1]))["baseline"]
assert re.fullmatch(r"[0-9a-f]{40}",base["commit"])
print(base["commit"])
PY
)"
printf '%s\n' "$base" > "$e/baseline.sha"
curl -fLsS --retry 3 --proto '=https' "https://codeload.github.com/Zhanfg/Charon/tar.gz/$base" -o "$w/baseline.tar.gz"
sha256sum "$w/baseline.tar.gz" > "$e/baseline-archive.sha256"
mkdir "$w/baseline"
tar -xzf "$w/baseline.tar.gz" --strip-components=1 -C "$w/baseline"
rm "$w/baseline.tar.gz"
python3 - "$lock" "$w/baseline" <<'PY' > "$e/baseline-verified-blobs.txt"
import hashlib,json,pathlib,sys
base=json.load(open(sys.argv[1]))["baseline"]
for name,want in base["critical_blobs"].items():
    raw=(pathlib.Path(sys.argv[2])/name).read_bytes()
    got=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if got!=want: raise SystemExit("baseline source blob mismatch: "+name)
    print(name,got)
PY
cmp "$w/baseline/arch/arm64/configs/gki_defconfig" "$w/common/arch/arm64/configs/gki_defconfig"
bindir="$(cat "$w/compiler-bindir")"
export PATH="$bindir:$w/build-tools/bin:$w/build-tools/path/linux-x86:$PATH"
test "$(command -v clang)" = "$bindir/clang"
test "$(command -v ld.lld)" = "$bindir/ld.lld"
clang --version > "$e/clang.txt"
grep -Eq 'clang version 18[.]' "$e/clang.txt"
ld.lld --version > "$e/lld.txt"
sha256sum "$bindir/clang" "$bindir/ld.lld" > "$e/compiler.sha256"
for target in baseline common; do
    src="$w/$target"
    out="$w/config-out-$target"
    mkdir "$out"
    args=(-C "$src" O="$out" ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu-)
    make "${args[@]}" gki_defconfig 2>&1 | tee "$e/$target-config.log"
    cp "$out/.config" "$e/$target-final.config"
    make "${args[@]}" savedefconfig 2>&1 | tee "$e/$target-savedefconfig.log"
    cp "$out/defconfig" "$e/$target-canonical.defconfig"
    cp "$out/defconfig" "$out/.config"
    make "${args[@]}" olddefconfig 2>&1 | tee "$e/$target-roundtrip.log"
    cp "$out/.config" "$e/$target-roundtrip.config"
done
python3 "$root/scripts/check-memory-oem-kconfig.py" \
    "$e/baseline-final.config" "$e/baseline-roundtrip.config" \
    "$e/common-final.config" "$e/common-roundtrip.config" | tee "$e/memory-oem-kconfig.json"
