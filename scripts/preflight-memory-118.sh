#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
e="$root/evidence"; w="$root/fast-work"
mkdir -p "$e" "$w"
export CHARON_BATCH=memory CHARON_CLANG_MAJOR=18
git -C "$root" rev-parse HEAD > "$e/control.sha"
bash "$root/scripts/prepare-fast-118.sh" "$w" "$e"
cd "$w/common"
bindir="$(cat "$w/compiler-bindir")"
export PATH="$bindir:$w/build-tools/bin:$w/build-tools/path/linux-x86:$PATH"
test "$(command -v clang)" = "$bindir/clang"
clang --version | tee "$e/clang.txt"
grep -Eq 'clang version 18[.]' "$e/clang.txt"
km() { make ARCH=arm64 LLVM=1 CROSS_COMPILE=aarch64-linux-gnu- CC=clang LD=ld.lld HOSTLD=ld.lld O=out "$@"; }
cp arch/arm64/configs/gki_defconfig "$e/source.defconfig"
km gki_defconfig 2>&1 | tee "$e/config.log"
km savedefconfig
cp out/defconfig "$e/source-canonical.defconfig"
python3 - "$root" "$e" <<'PYCONF'
import sys,json
from pathlib import Path
sys.path.insert(0,sys.argv[1]+"/preflight")
from runner import read_config,diff
p=Path(sys.argv[2])
d=diff(read_config(p/"source.defconfig"),read_config(p/"source-canonical.defconfig"))
(p/"source-canonical-delta.json").write_text(json.dumps(d,indent=2)+"\n")
if d: raise SystemExit("source configuration semantics changed; inspect evidence")
PYCONF
# Compile and fingerprint the off/on configurations with the same toolchain.
# Ownership probing is deliberately incompatible with this fixture.
scripts/config --file out/.config -e ZRAM -e SWAP -d ZRAM_CHARON_SWAP_OWNER
if [[ "${CHARON_MEMORY_RUNTIME:-0}" == 1 ]]; then
 scripts/config --file out/.config -e DEVTMPFS -e FTRACE -e EVENT_TRACING -e KALLSYMS \
  -e PROC_FS -e SYSFS -e CGROUPS -e MEMCG -e DEBUG_KERNEL -e PROVE_LOCKING -e DEBUG_ATOMIC_SLEEP \
  -e DEBUG_FS -e FAULT_INJECTION -e FAULT_INJECTION_DEBUG_FS -e FAIL_MAKE_REQUEST \
  -e KASAN -e KASAN_GENERIC -e KASAN_OUTLINE -d KASAN_SW_TAGS -d KASAN_HW_TAGS \
  -d KASAN_INLINE -d ZSWAP
fi
km olddefconfig 2>&1 | tee "$e/control-overlay.log"
grep -qx '# CONFIG_CHARON_KCOMPRESSD_FIXTURE is not set' out/.config
for name in ZRAM SWAP ARM64_4K_PAGES ZRAM_DEF_COMP_LZ4; do
 grep -qx "CONFIG_$name=y" out/.config
done
cp out/.config "$e/control.config"
km -j2 mm/page_io.o 2>&1 | tee "$e/targeted-control.log"
test -s out/mm/page_io.o
sha256sum out/mm/page_io.o > "$e/control-object-sha256.txt"
llvm-nm --defined-only out/mm/page_io.o > "$e/control-symbols.txt"
if grep -Eq '[[:space:]]charon_compress_run$' "$e/control-symbols.txt"; then exit 3; fi

scripts/config --file out/.config -e CHARON_KCOMPRESSD_FIXTURE
km olddefconfig 2>&1 | tee "$e/overlay.log"
for name in ZRAM SWAP ARM64_4K_PAGES ZRAM_DEF_COMP_LZ4 CHARON_KCOMPRESSD_FIXTURE; do
 grep -qx "CONFIG_$name=y" out/.config
done
if grep -qx 'CONFIG_ZRAM_CHARON_SWAP_OWNER=y' out/.config; then exit 4; fi
cp out/.config "$e/final.config"
km savedefconfig
cp out/defconfig "$e/canonical.defconfig"
cp out/defconfig "$e/roundtrip.config"
km KCONFIG_CONFIG="$e/roundtrip.config" olddefconfig
python3 "$root/preflight/runner.py" --report "$e/config.json" config --final "$e/final.config" --roundtrip "$e/roundtrip.config"
km -j2 mm/page_io.o 2>&1 | tee "$e/targeted-build.log"
test -s out/mm/page_io.o
sha256sum out/mm/page_io.o > "$e/object-sha256.txt"
llvm-nm --defined-only out/mm/page_io.o > "$e/fixture-symbols.txt"
grep -Eq '[[:space:]]charon_compress_run$' "$e/fixture-symbols.txt"
printf '%s\n' 'M02 targeted object only; no full link, ABI/KMI, guest execution, or flashable artifact.' > "$e/limitations.txt"

if [[ "${CHARON_MEMORY_RUNTIME:-0}" == 1 ]]; then
 for name in DEVTMPFS FTRACE EVENT_TRACING KALLSYMS PROC_FS SYSFS CGROUPS MEMCG LOCKDEP PROVE_LOCKING DEBUG_ATOMIC_SLEEP DEBUG_FS FAULT_INJECTION FAULT_INJECTION_DEBUG_FS FAIL_MAKE_REQUEST KASAN KASAN_GENERIC KASAN_OUTLINE; do
  grep -qx "CONFIG_$name=y" out/.config
 done
 if grep -qx 'CONFIG_ZSWAP=y' out/.config; then exit 5; fi
 km -j"$(nproc)" Image 2>&1 | tee "$e/runtime-build.log"
 test -s out/arch/arm64/boot/Image
 cmp "$e/final.config" out/.config
 bash "$root/scripts/run-charon-m02-guest.sh" "$w/common" "$e"
fi
