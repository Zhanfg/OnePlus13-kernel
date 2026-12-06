#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Pin the manifest to this build-control checkout, not the moving main ref.
control_sha="$(git -C "$root" rev-parse --verify HEAD^{commit})"
manifest=manifests/oem-container-pinned.xml
e="$root/evidence"
mkdir -p "$e" "$root/oki"
cd "$root/oki"
phase="${1:-all}"
case "$phase" in sync|build|all) ;; *) exit 2;; esac
if [[ "$phase" != build ]]; then
test ! -e .repo
printf '%s\n' "$control_sha" > "$e/control.sha"
repo init -u https://github.com/Zhanfg/OnePlus13-kernel.git -b "$control_sha" -m "$manifest" --depth=1
fi
verify_manifest() {
  local observed_sha
  observed_sha="$(git -C .repo/manifests rev-parse --verify HEAD^{commit})"
  if [[ "$observed_sha" != "$control_sha" ]]; then
    printf 'Manifest commit mismatch: expected %s, got %s\n' "$control_sha" "$observed_sha" >&2
    return 1
  fi
  cmp "$root/$manifest" ".repo/manifests/$manifest"
}
verify_manifest
if [[ "$phase" != build ]]; then
for attempt in 1 2 3; do
  if repo sync -c --no-clone-bundle --no-tags --optimized-fetch --retry-fetches=2 -j2 2>&1 | tee -a "$e/sync.log"; then break; fi
  if [[ "$attempt" == 3 ]]; then exit 1; fi
  sleep "$((attempt * 15))"
done
fi
verify_manifest
repo manifest -r -o "$e/resolved.xml"
python3 "$root/scripts/verify-resolved-manifest.py" "$root/$manifest" "$e/resolved.xml"
common="$PWD/kernel_platform/common"
msm="$PWD/kernel_platform/msm-kernel"
test "$(git -C "$common" rev-parse HEAD)" = a7d1856aea470876f0d6d2262c58279fc055e39f
test "$(git -C "$msm" rev-parse HEAD)" = 6028f47faddaa27700f8dd3a1d83906ea8f27170
if [[ "$phase" == sync ]]; then
  printf '%s\n' "$control_sha" > "$e/sync.ok"
  exit 0
fi
if [[ "$phase" == build ]]; then
  test "$(cat "$e/sync.ok")" = "$control_sha"
fi
for p in "$common" "$msm"; do
  if ! git -C "$p" tag --points-at HEAD | grep -q '^abogki'; then
    git -C "$p" tag -f abogki500782043 HEAD
  fi
done
# The pinned vendor wrapper overlays common headers with symlinks. Its
# sorttable.c needs the vendor template, which this common pin no longer has.
builder="$msm/build_with_bazel.py"
test "$(git hash-object "$builder")" = cf8cf4f8505d15ffd9108a8d2bc3093cbf4d58bb
test "$(git hash-object "$msm/scripts/sorttable.h")" = a7c5445baf0027b720ee2df6b7e1799faea8eaa8
test ! -e "$common/scripts/sorttable.h" && test ! -L "$common/scripts/sorttable.h"
git -C "$msm" apply --check "$root/patches/oem-keep-vendor-sorttable-header.patch"
git -C "$msm" apply "$root/patches/oem-keep-vendor-sorttable-header.patch"
audit_builder="$(git hash-object "$builder")"
test "$audit_builder" = 2aefe15f1ff1ebb2ef0b1145aedb0c6ed34ead54
printf '%s\n' "$audit_builder" > "$e/oem-builder.blob"
./kernel_platform/oplus/build/oplus_build_kernel.sh sun perf 2>&1 | tee "$e/build.log"
image=''
for p in "$PWD/kernel_platform/out/msm-kernel-sun-perf/dist/Image" "$PWD/kernel_platform/out/msm-kernel-sun-perf/Image" "$PWD/out/dist/Image"; do
  if [[ -s "$p" ]]; then image="$p"; break; fi
done
test -n "$image"
sha256sum "$image" > "$e/Image.sha256"
bash "$common/scripts/extract-ikconfig" "$image" > "$e/final.config"
python3 - "$root/configs/container-vm.required" "$e/final.config" <<'CHECK'
import sys
expected=set(open(sys.argv[1]).read().splitlines())
actual=set(open(sys.argv[2]).read().splitlines())
missing=sorted(expected-actual)
if missing:
    print('Final image missing:',*missing,sep='\n')
    sys.exit(1)
print('All requested options found in Image IKCONFIG.')
CHECK
find "$PWD/out" "$PWD/kernel_platform/out" -type f \( -name Module.symvers -o -name modules.load -o -name modules.order \) -print 2>/dev/null | sort > "$e/module-artifacts.txt" || true
printf 'Candidate only; no KMI or device acceptance. Do not flash.\n' > "$e/DO_NOT_FLASH.txt"
