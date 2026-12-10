#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
profile="${OEM118_PROFILE:-stock}"
case "$profile" in stock|memory-lz4|preview-01) ;; *) exit 2;; esac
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
if [[ "$profile" == "preview-01" ]]; then
 lock="$root/sources/preview-01-oem-118.json"
 cp "$lock" "$e/preview-source-lock.json"
 python3 "$root/scripts/stage-preview01-oem.py" stage "$lock" "$common" | tee "$e/common.sha"
 git -C "$common" write-tree > "$e/common.tree"
else
 python3 "$root/scripts/configure-memory-118.py" "$cfg" "$profile"
fi
git -C "$common" diff HEAD -- arch/arm64/configs/gki_defconfig > "$e/memory-config.diff"
./kernel_platform/oplus/build/oplus_build_kernel.sh sun perf 2>&1 | tee "$e/build.log"
dist="$PWD/kernel_platform/out/msm-kernel-sun-perf/dist"
image="$dist/Image"
test -s "$image"
sha256sum "$image" > "$e/Image.sha256"
bash "$common/scripts/extract-ikconfig" "$image" > "$e/final.config"
if [[ "$profile" == "preview-01" ]]; then
 python3 "$root/scripts/stage-preview01-oem.py" config "$lock" "$e/final.config" | tee "$e/preview-validation.txt"
else
 python3 "$root/scripts/check-oem118-memory.py" "$e/final.config" "$profile" | tee "$e/memory-validation.txt"
fi
for f in Module.symvers modules.load modules.order; do
 if [[ -s "$dist/$f" ]]; then cp "$dist/$f" "$e/$f"; fi
done
test -s "$e/Module.symvers"
# Compare against original OEM fixture in a separate acceptance step; no flashable output.
printf '%s\n' 'Research build only. Exact target firmware KMI and device acceptance required. Do not flash.' > "$e/DO_NOT_FLASH.txt"

if [[ "$profile" == "preview-01" ]]; then
 out="$root/preview-build-inputs"
 mkdir -p "$out"
 cp "$image" "$out/Image"
 cp "$e/DO_NOT_FLASH.txt" "$e/preview-source-lock.json" "$e/final.config" "$out/"
 if test -s "$dist/modules.builtin"; then cp "$dist/modules.builtin" "$e/"; fi
 (cd "$dist"; find . -type f -name '*.ko' -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum) > "$e/dist-module-sha256.txt"
 python3 - "$dist" "$out" "$lock" <<'PYMODULES'
from collections import defaultdict
import hashlib, json, shutil, sys
from pathlib import Path
dist, out, lock = map(Path, sys.argv[1:])
wanted = {Path(p).name for p in json.loads(lock.read_text())["required_new_modules"]}
found = defaultdict(dict)
for p in dist.rglob("*.ko"):
    if p.name in wanted and p.is_file() and not p.is_symlink():
        with p.open("rb") as src:
            digest = hashlib.file_digest(src, "sha256").hexdigest()
        found[p.name][digest] = p
(out / "modules").mkdir()
report = {}
for name in sorted(wanted):
    hashes = found[name]
    report[name] = sorted(hashes)
    if len(hashes) == 1:
        shutil.copyfile(next(iter(hashes.values())), out / "modules" / name)
(out / "optional-module-inventory.json").write_text(json.dumps(report, indent=2) + "\n")
PYMODULES
 (cd "$out"; find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS)
fi
