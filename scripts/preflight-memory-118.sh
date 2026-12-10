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
scripts/config --file out/.config -e ZRAM -e DEVTMPFS -e PROC_FS -e SYSFS \
 -e CRYPTO_LZ4KD -e CRYPTO_ZSTD_PAGE -e ZRAM_CHARON_SDDC_EXPERIMENTAL \
 -e ZRAM_CHARON_SDDC_SHADOW -e ZRAM_CHARON_SDDC_ALIAS_FIXTURE -e ZRAM_CHARON_SDDC_DELTA_FIXTURE -d SWAP \
 -d ZRAM_CHARON_SWAP_OWNER -d ZRAM_CHARON_WB_PACK_FIXTURE \
 -e DEBUG_KERNEL -e KASAN -e KASAN_GENERIC -e KASAN_OUTLINE \
 -d KASAN_SW_TAGS -d KASAN_HW_TAGS -d KASAN_INLINE -e PROVE_LOCKING -e DEBUG_ATOMIC_SLEEP
profile="$root/config/memory-preview-02/alias-delta.config"
cp out/.config "$w/base-before-fragment.config"
bash scripts/kconfig/merge_config.sh -m -O out "$w/base-before-fragment.config" "$profile" | tee "$e/profile-merge.log"
km olddefconfig 2>&1 | tee "$e/overlay.log"
python3 - "$profile" out/.config <<'PYPROFILE'
from pathlib import Path
import re, sys
expected = Path(sys.argv[1]).read_text().splitlines()
actual = set(Path(sys.argv[2]).read_text().splitlines())
for line in expected:
    if line.startswith("CONFIG_") and line not in actual:
        raise SystemExit("missing staged assignment: " + line)
    m = re.fullmatch(r"# (CONFIG_\w+) is not set", line)
    if m and any(el.startswith(m[1] + "=") and not el.endswith("=n") for el in actual):
        raise SystemExit("negative assignment leaked: " + line)
PYPROFILE
cp "$profile" "$e/memory-preview-profile.config"
for name in ZRAM ZRAM_CHARON_SDDC_SHADOW ZRAM_CHARON_SDDC_ALIAS_FIXTURE ZRAM_CHARON_SDDC_DELTA_FIXTURE CRYPTO_LZ4KD ARM64_4K_PAGES ZRAM_DEF_COMP_LZ4 KASAN KASAN_GENERIC KASAN_OUTLINE LOCKDEP PROVE_LOCKING DEBUG_ATOMIC_SLEEP; do
 grep -qx "CONFIG_$name=y" out/.config
done
grep -qx '# CONFIG_SWAP is not set' out/.config
grep -qx 'CONFIG_KUNIT=y' out/.config
grep -qx 'CONFIG_ZRAM_CHARON_SDDC_KUNIT_TEST=y' out/.config
cp out/.config "$e/final.config"
km savedefconfig
cp out/defconfig "$e/canonical.defconfig"
cp out/defconfig "$e/roundtrip.config"
km KCONFIG_CONFIG="$e/roundtrip.config" olddefconfig
python3 "$root/preflight/runner.py" --report "$e/config.json" config --final "$e/final.config" --roundtrip "$e/roundtrip.config"
cc -std=c17 -O2 -Wall -Wextra -Werror -Idrivers/block/zram \
 drivers/block/zram/charon_sddc_delta.c \
 Documentation/charon/memory/tests/sddc-sparse-workspace.c -o "$w/sddc-sparse-host"
"$w/sddc-sparse-host"
set -- drivers/block/zram/charon_sddc_delta.o drivers/block/zram/zram_drv.o drivers/block/zram/charon_sddc_record.o drivers/block/zram/charon_sddc_lz4kd.o drivers/block/zram/charon_sddc_pool_test.o drivers/block/zram/charon_sddc_record_test.o
km -j2 "$@" 2>&1 | tee "$e/targeted-build.log"
for obj; do test -s "out/$obj"; sha256sum "out/$obj"; done > "$e/object-sha256.txt"
if [[ "${CHARON_MEMORY_RUNTIME:-0}" == 1 ]]; then
 km -j"$(nproc)" Image 2>&1 | tee "$e/runtime-build.log"
 test -s out/arch/arm64/boot/Image
 cmp "$e/final.config" out/.config
 test -s out/vmlinux.symvers
 cp out/vmlinux.symvers "$e/cumulative-alias-delta.vmlinux.symvers"
 sha256sum "$e/cumulative-alias-delta.vmlinux.symvers" > "$e/cumulative-symvers.sha256"
 bash "$root/scripts/run-charon-delta-guest.sh" "$w/common" "$e"
fi
