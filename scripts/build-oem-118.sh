#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
profile="${OEM118_PROFILE:-stock}"
case "$profile" in stock|memory-lz4) ;; *) exit 2;; esac
e="$root/evidence"
mkdir -p "$e" "$root/oki"
control_sha="$(git -C "$root" rev-parse HEAD)"
manifest=manifests/oem-118-pinned.xml
cd "$root/oki"
printf '%s\n' "$control_sha" > "$e/control.sha"
printf '%s\n' "$profile" > "$e/profile.txt"
repo init -u https://github.com/Zhanfg/OnePlus13-kernel.git -b "$control_sha" -m "$manifest" --depth=1
test "$(git -C .repo/manifests rev-parse HEAD)" = "$control_sha"
cmp "$root/$manifest" ".repo/manifests/$manifest"
for attempt in 1 2 3; do
 if repo sync -c --no-clone-bundle --no-tags --optimized-fetch --retry-fetches=2 -j2 2>&1 | tee -a "$e/sync.log"; then break; fi
 test "$attempt" != 3
 sleep "$((attempt * 15))"
done
repo manifest -r -o "$e/resolved.xml"
python3 "$root/scripts/verify-118-manifest.py" "$root/$manifest" "$e/resolved.xml"
common="$PWD/kernel_platform/common"
msm="$PWD/kernel_platform/msm-kernel"
test "$(git -C "$common" rev-parse HEAD)" = e1b346b6b4f4096eb342ae3684838a942fd6f6c4
test "$(git -C "$msm" rev-parse HEAD)" = 6028f47faddaa27700f8dd3a1d83906ea8f27170
test "$(git -C "$PWD" rev-parse HEAD)" = d50b305f7da9e14715a25120a4ac7b1a4b8b97c3
# OEM wrapper expects an abogki tag; record any local build-only tag explicitly.
for p in "$common" "$msm"; do
 if ! git -C "$p" tag --points-at HEAD | grep -q '^abogki'; then
  git -C "$p" tag abogki500782043 HEAD
  printf '%s\t%s\n' "$p" "local build-only compatibility tag abogki500782043" >> "$e/local-tags.txt"
 fi
done
cfg="$common/arch/arm64/configs/gki_defconfig"
cp "$cfg" "$e/oem.gki_defconfig"
if [[ "$profile" == memory-lz4 ]]; then
 # A single native choice change; preserve zram/zsmalloc as modules and OEM ABI protections.
 python3 - "$cfg" <<'CONFIG'
import sys
from pathlib import Path
p=Path(sys.argv[1]); s=p.read_text()
anchor="CONFIG_ZRAM=m\n"
assert s.count(anchor)==1, "unexpected OEM zram config"
assert not any(l.startswith("CONFIG_ZRAM_DEF_COMP_") for l in s.splitlines()), "unexpected explicit compressor choice"
p.write_text(s.replace(anchor, anchor+"CONFIG_ZRAM_DEF_COMP_LZ4=y\n", 1))
CONFIG
fi
git -C "$common" diff -- arch/arm64/configs/gki_defconfig > "$e/memory-config.diff"
./kernel_platform/oplus/build/oplus_build_kernel.sh sun perf 2>&1 | tee "$e/build.log"
dist="$PWD/kernel_platform/out/msm-kernel-sun-perf/dist"
image="$dist/Image"
test -s "$image"
sha256sum "$image" > "$e/Image.sha256"
bash "$common/scripts/extract-ikconfig" "$image" > "$e/final.config"
python3 "$root/scripts/check-oem118-memory.py" "$e/final.config" "$profile" | tee "$e/memory-validation.txt"
for f in Module.symvers modules.load modules.order; do
 if [[ -s "$dist/$f" ]]; then cp "$dist/$f" "$e/$f"; fi
done
test -s "$e/Module.symvers"
# Compare against original OEM fixture in a separate acceptance step; no flashable output.
printf '%s\n' 'Research build only. Exact target firmware KMI and device acceptance required. Do not flash.' > "$e/DO_NOT_FLASH.txt"
