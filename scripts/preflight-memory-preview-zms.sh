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
scripts/config --file out/.config -e ZRAM -e KUNIT -e CRYPTO_LZ4KD -e CRYPTO_ZSTD_PAGE -e ZRAM_CHARON_SDDC_EXPERIMENTAL -e ZRAM_CHARON_SDDC_KUNIT_TEST -e ZRAM_CHARON_SDDC_SHADOW
if [[ "${CHARON_MEMORY_RUNTIME:-0}" == 1 ]]; then
 scripts/config --file out/.config -e DEVTMPFS -e SWAP -e MEMCG -e ZRAM_CHARON_SWAP_OWNER -e ZRAM_TRACK_ENTRY_ACTIME -e ZRAM_WRITEBACK -e ZRAM_CHARON_WB_LIFETIME -e ZRAM_CHARON_WB_COMPRESSED -e ZRAM_CHARON_WB_PACK_FIXTURE -e BLK_DEV_RAM -e BLK_DEV_DM -e DM_CRYPT -e CRYPTO_AES -e CRYPTO_XTS -e DEBUG_FS -e FAULT_INJECTION -e FAULT_INJECTION_DEBUG_FS -e FAIL_MAKE_REQUEST
 scripts/config --file out/.config -e DEBUG_KERNEL -e KASAN -e KASAN_GENERIC -e KASAN_OUTLINE -d KASAN_SW_TAGS -d KASAN_HW_TAGS -d KASAN_INLINE -e PROVE_LOCKING -e DEBUG_ATOMIC_SLEEP -e HOTPLUG_CPU
fi
profile="$root/config/memory-preview-02/zms.config"
cp out/.config "$w/zms-base.config"
bash scripts/kconfig/merge_config.sh -m -O out "$w/zms-base.config" "$profile" | tee "$e/profile-merge.log"
km olddefconfig 2>&1 | tee "$e/overlay.log"
python3 - "$profile" out/.config <<'PYPROFILE'
from pathlib import Path
import re, sys
rows = set(Path(sys.argv[2]).read_text().splitlines())
for line in Path(sys.argv[1]).read_text().splitlines():
    if line.startswith("CONFIG_") and line not in rows:
        raise SystemExit("missing ZMS profile flag: " + line)
    m = re.fullmatch(r"# (CONFIG_\w+) is not set", line)
    if m and any(v.startswith(m[1] + "=") and not v.endswith("=n") for v in rows):
        raise SystemExit("disallowed ZMS combination: " + line)
PYPROFILE
cp "$profile" "$e/memory-preview-profile.config"
if [[ "${CHARON_MEMORY_RUNTIME:-0}" == 1 ]]; then
 for name in KASAN KASAN_GENERIC KASAN_OUTLINE LOCKDEP PROVE_LOCKING DEBUG_ATOMIC_SLEEP HOTPLUG_CPU; do grep -qx "CONFIG_$name=y" out/.config; done
fi
if [[ "${CHARON_MEMORY_RUNTIME:-0}" == 1 ]]; then grep -qx 'CONFIG_DEVTMPFS=y' out/.config; grep -qx 'CONFIG_SWAP=y' out/.config; grep -qx 'CONFIG_ZRAM_CHARON_SWAP_OWNER=y' out/.config; grep -qx 'CONFIG_ZRAM_MULTI_COMP=y' out/.config; grep -qx 'CONFIG_ZRAM_TRACK_ENTRY_ACTIME=y' out/.config; grep -qx 'CONFIG_ZRAM_WRITEBACK=y' out/.config; grep -qx 'CONFIG_ZRAM_CHARON_WB_LIFETIME=y' out/.config; grep -qx 'CONFIG_ZRAM_CHARON_WB_COMPRESSED=y' out/.config; grep -qx 'CONFIG_ZRAM_CHARON_WB_PACK_FIXTURE=y' out/.config; grep -qx 'CONFIG_BLK_DEV_RAM=y' out/.config; grep -qx 'CONFIG_BLK_DEV_DM=y' out/.config; grep -qx 'CONFIG_DM_CRYPT=y' out/.config; grep -qx 'CONFIG_CRYPTO_AES=y' out/.config; grep -qx 'CONFIG_CRYPTO_XTS=y' out/.config; for name in DEBUG_FS FAULT_INJECTION FAULT_INJECTION_DEBUG_FS FAIL_MAKE_REQUEST; do grep -qx "CONFIG_$name=y" out/.config; done; fi
for name in ZRAM KUNIT CRYPTO_LZ4KD CRYPTO_ZSTD_PAGE ZRAM_CHARON_SDDC_EXPERIMENTAL ZRAM_CHARON_SDDC_KUNIT_TEST ZRAM_CHARON_SDDC_SHADOW ARM64_4K_PAGES ZRAM_DEF_COMP_LZ4; do
 grep -qx "CONFIG_$name=y" out/.config
done
cp out/.config "$e/final.config"
km savedefconfig
cp out/defconfig "$e/canonical.defconfig"
cp out/defconfig "$e/roundtrip.config"
km KCONFIG_CONFIG="$e/roundtrip.config" olddefconfig
cmp "$e/final.config" out/.config
python3 "$root/preflight/runner.py" --report "$e/config.json" config --final "$e/final.config" --roundtrip "$e/roundtrip.config"
set -- crypto/lz4kd.o crypto/zstd-page.o lib/lz4kd/lz4kd_encode.o lib/lz4kd/lz4kd_decode.o drivers/block/zram/zcomp.o drivers/block/zram/zram_drv.o drivers/block/zram/charon_sddc_delta.o drivers/block/zram/charon_sddc_lz4kd.o drivers/block/zram/charon_sddc_pool.o drivers/block/zram/charon_sddc_observer.o drivers/block/zram/charon_sddc_signature.o drivers/block/zram/charon_sddc_record.o drivers/block/zram/charon_sddc_pool_test.o drivers/block/zram/charon_sddc_record_test.o
km -j2 "$@" 2>&1 | tee "$e/targeted-build.log"
for target in "$@"; do test -s "out/$target"; sha256sum "out/$target"; done > "$e/object-sha256.txt"
printf '%s\n' 'Targeted objects only; no full link, CRC acceptance, KUnit execution or flashable artifact.' > "$e/limitations.txt"

if [[ "${CHARON_MEMORY_RUNTIME:-0}" == 1 ]]; then
 km -j"$(nproc)" Image 2>&1 | tee "$e/runtime-build.log"
 test -s out/arch/arm64/boot/Image
 cmp "$e/final.config" out/.config
 test -s out/vmlinux.symvers
 cp out/vmlinux.symvers "$e/cumulative-zms.vmlinux.symvers"
 sha256sum "$e/cumulative-zms.vmlinux.symvers" > "$e/cumulative-zms-symvers.sha256"
 bash "$root/scripts/run-memory-shadow-preview-guest.sh" "$w/common" "$e"
fi
