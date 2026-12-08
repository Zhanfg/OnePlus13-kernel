#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Pin the manifest to this build-control checkout, not the moving main ref.
control_sha="$(git -C "$root" rev-parse --verify HEAD^{commit})"
profile="${2:-candidate}"
defconfig_blob=""
official=0
hibernate=0
dma=0
case "$profile" in
  candidate|candidate-common)
    manifest=manifests/oem-container-pinned.xml
    common_sha=adad4e7d3bce77c14b020de66e91b005c4ee0055
    ;;
  prefeature-kmi-control)
    manifest=manifests/oem-prefeature-kmi-control-pinned.xml
    common_sha=4cc9342f30eafc53e2c94ff101834e3562f53fcd
    defconfig_blob=b842b26524c3c9655d58232d9a33bc15360204a8
    ;;
  namespace-ipc-kmi-control)
    manifest=manifests/oem-namespace-ipc-kmi-control-pinned.xml
    common_sha=a63fdace31029c818dbf9e9ea4c07ee2b09801cd
    defconfig_blob=55d072bb7b35a1d32247ce5a39edcb7012c316ca
    ;;
  userns-kmi-control)
    manifest=manifests/oem-userns-kmi-control-pinned.xml
    common_sha=13e3a3e1b4df998477ba6bcd37c13337e2d269fc
    defconfig_blob=51a58f9e2c9d3ac9d20273cbeadc556504bd9e7d
    ;;
  ipc-pid-kmi-control)
    manifest=manifests/oem-ipc-pid-kmi-control-pinned.xml
    common_sha=3f0fbc6602d022e0edcdbec8297a8ad37c29bef6
    defconfig_blob=9661d384b69dee54369db3cab82d7fb0af390dd0
    ;;
  pid-only-kmi-control)
    manifest=manifests/oem-pid-only-kmi-control-pinned.xml
    common_sha=50577d9dcf293369aceb052aa9ca3ff77ed2ddef
    defconfig_blob=dd57682c76dbbd656a5cf15e5d4b43ef2f52c19a
    ;;
  ipc-checkpoint-kmi-control)
    manifest=manifests/oem-ipc-checkpoint-kmi-control-pinned.xml
    common_sha=64acaa2f619567b52169c368414b40f575c3b679
    defconfig_blob=43e9f0fbb9a01ac351892bc0dd5c807398f76ea3
    ;;
  sysvipc-only-kmi-control)
    manifest=manifests/oem-sysvipc-only-kmi-control-pinned.xml
    common_sha=5e2f53a96a0c34825e1762e1bd67769af0206e5f
    defconfig_blob=a6d81a2551be423414266122e0f3fc7090de6996
    ;;
  sysvipc-task-storage)
    manifest=manifests/oem-sysvipc-task-storage-pinned.xml
    common_sha=ce53016284f1d5a8f812a3f2d3f31808f4e0edbd
    defconfig_blob=8658de41e2d747a0c815416b74d2e226ca1a3027
    ;;
  full-no-sysvipc-kmi-control)
    manifest=manifests/oem-full-no-sysvipc-kmi-control-pinned.xml
    common_sha=9cd1708731b5fa0437d7c308399c9c4584c1af87
    defconfig_blob=f45f2b413905cf134f6ad5638653418c0a41f351
    ;;
  bridge-netfilter-kmi-control)
    manifest=manifests/oem-bridge-netfilter-kmi-control-pinned.xml
    common_sha=34370270fd9a90cdf11dcf4797685719967a5047
    defconfig_blob=f0de0626eaec59f4feca7ca06c20d7ef15d442ec
    ;;
  cgroup-kmi-control)
    manifest=manifests/oem-cgroup-kmi-control-pinned.xml
    common_sha=681ae88a8b7c83111412019535ff2ce1415e4ed2
    defconfig_blob=95f9d3a32be444fdd71994c8df444b01622b837b
    ;;
  remaining-features-kmi-control)
    manifest=manifests/oem-remaining-features-kmi-control-pinned.xml
    common_sha=3713914e5a8203d53b93ad3046daa7d63b215dd4
    defconfig_blob=f03f85adca737cf79323f1d0277cb6d27f1ca83b
    ;;
  official-control|official-hibernate-control|official-dma-control|official-hibernate-dma-control)
    manifest=manifests/oem-official-control-pinned.xml
    common_sha=e1b346b6b4f4096eb342ae3684838a942fd6f6c4
    official=1
    ;;
  *) printf 'Unknown OEM profile: %s\n' "$profile" >&2; exit 2;;
esac
case "$profile" in official-hibernate-control|official-hibernate-dma-control) hibernate=1;; esac
case "$profile" in official-dma-control|official-hibernate-dma-control) dma=1;; esac
symtypes="${OEM_KMI_SYMTYPES:-0}"
case "$symtypes:$profile" in
  0:*|1:prefeature-kmi-control|1:sysvipc-only-kmi-control|1:sysvipc-task-storage) ;;
  *) printf 'Symtypes collection requires the pre-feature or SYSVIPC profile.\n' >&2; exit 2;;
esac
case "${OEM_SYSVIPC_GUEST:-0}:$profile" in
  0:*|1:sysvipc-only-kmi-control|1:sysvipc-task-storage) ;;
  *) printf 'The guest smoke requires an isolated SYSVIPC control.\n' >&2; exit 2;;
esac
isolated=0
if [[ "$profile" == candidate-common || -n "$defconfig_blob" ]]; then
  isolated=1
fi
e="$root/evidence"
mkdir -p "$e" "$root/oki"
cd "$root/oki"
phase="${1:-all}"
case "$phase" in sync|build|all) ;; *) exit 2;; esac
if [[ "$phase" != build ]]; then
test ! -e .repo
printf '%s\n' "$control_sha" > "$e/control.sha"
printf '%s\n' "$profile" > "$e/build-profile.txt"
printf '%s\n' "$symtypes" > "$e/kmi-symtypes-requested.txt"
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
test "$(git -C "$common" rev-parse HEAD)" = "$common_sha"
if [[ -n "$defconfig_blob" ]]; then
  test "$(git hash-object "$common/arch/arm64/configs/gki_defconfig")" = "$defconfig_blob"
fi
test "$(git -C "$msm" rev-parse HEAD)" = 6028f47faddaa27700f8dd3a1d83906ea8f27170
if [[ "$phase" == sync ]]; then
  printf '%s\n' "$control_sha" > "$e/sync.ok"
  exit 0
fi
if [[ "$phase" == build ]]; then
  test "$(cat "$e/sync.ok")" = "$control_sha"
  test "$(cat "$e/build-profile.txt")" = "$profile"
  test "$(cat "$e/kmi-symtypes-requested.txt")" = "$symtypes"
fi
for p in "$common" "$msm"; do
  if ! git -C "$p" tag --points-at HEAD | grep -q '^abogki'; then
    git -C "$p" tag -f abogki500782043 HEAD
  fi
done
if (( hibernate )); then
  bash "$root/scripts/apply-oem-hibernate-control.sh" "$common" "$msm" "$e"
fi
if (( dma )); then
  bash "$root/scripts/apply-oem-dma-control.sh" "$common" "$msm" "$e"
fi
if (( hibernate && dma )); then
  # Require the combined worktrees to produce both independently verified replays.
  (
    cd "$e"
    sha256sum -c <<'CHECK'
89c050e5f3041359443ce0ce94c463772f626b58184afed6dd74cc3f0391e6e1  hibernate-transplant-blobs.tsv
d763363fa9180c15e2d10f974c814844fe478de9c6e33f5810452563e6d28a08  dma-transplant-blobs.tsv
CHECK
  )
fi
if [[ "$profile" == candidate ]]; then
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
fi
if (( isolated )); then
  # Compile the pinned common commit in isolation; never enter the OEM header overlay.
  (
    cd "$PWD/kernel_platform"
    bash "$root/scripts/build-candidate-common.sh" "$e" "$PWD/../bazel-cache" "$symtypes"
  ) 2>&1 | tee "$e/build.log"
  image="$(cat "$e/common-image.path")"
else
  ./kernel_platform/oplus/build/oplus_build_kernel.sh sun perf 2>&1 | tee "$e/build.log"
  # This is the vendor wrapper's explicit sun perf 4K dist, never dist16k.
  image="$PWD/kernel_platform/out/msm-kernel-sun-perf/dist/Image"
fi
test -s "$image"
sha256sum "$image" > "$e/Image.sha256"
bash "$common/scripts/extract-ikconfig" "$image" > "$e/final.config"
requirements="$root/configs/container-vm.required"
if (( official )); then
  # Official source is a comparison, not a feature candidate.
  printf '%s\n' 'CONFIG_ARM64_4K_PAGES=y' > "$e/official-required.config"
  if (( dma )); then
    printf '%s\n' 'CONFIG_ARCH_HAS_BATCHED_DMA_SYNC=y' >> "$e/official-required.config"
  fi
  requirements="$e/official-required.config"
elif [[ -n "$defconfig_blob" ]]; then
  requirements="$root/configs/$profile.required"
fi
python3 - "$requirements" "$e/final.config" <<'CHECK'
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
# Retain only text evidence, never an Image, vmlinux, boot package or vendor module.
if (( ! isolated )); then
  dist="$(dirname "$image")"
  for f in Module.symvers modules.load; do
    if [[ -s "$dist/$f" ]]; then
      cp -- "$dist/$f" "$e/$f"
    fi
  done
fi
if [[ -s "$e/Module.symvers" ]]; then
  (cd "$e" && sha256sum Module.symvers > Module.symvers.sha256)
fi
printf '%s build only; no KMI or device acceptance. Do not flash.\n' "$profile" > "$e/DO_NOT_FLASH.txt"
