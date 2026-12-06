#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/configs/fusion-v3-p1.lock"
OKI="${OKI_WORKSPACE:?Set OKI_WORKSPACE to a dedicated empty CI workspace}"
EVIDENCE="${EVIDENCE_DIR:?Set EVIDENCE_DIR}"
MODE="${1:-candidate}"
case "$MODE" in baseline|candidate) ;; *) exit 2 ;; esac
mkdir -p "$OKI" "$EVIDENCE"
OKI="$(realpath "$OKI")"; EVIDENCE="$(realpath "$EVIDENCE")"
test ! -e "$OKI/out/dist/Image" || { echo 'Refusing stale build output'; exit 2; }
cd "$OKI"
MANIFEST=manifests/oneplus_13_b_20261013_pinned.xml
repo init -u https://github.com/Zhanfg/OnePlus13-kernel.git -b integration/fusion-v3-fullstack -m "$MANIFEST"
cmp "$ROOT/$MANIFEST" ".repo/manifests/$MANIFEST"
for attempt in 1 2 3; do
  if repo sync -c --no-clone-bundle --no-tags --optimized-fetch --retry-fetches=2 -j4 2>&1 | tee -a "$EVIDENCE/repo-sync.log"; then
    break
  fi
  if [[ "$attempt" == 3 ]]; then exit 1; fi
  sleep "$((attempt * 15))"
done
repo manifest -r -o "$EVIDENCE/official-manifest.xml"
# Compare actual resolved revisions against all pinned projects, not only common.
python3 - "$ROOT/$MANIFEST" "$EVIDENCE/official-manifest.xml" <<'PY'
import sys, xml.etree.ElementTree as ET
def projects(f):
    return {(p.get('path',p.get('name')),p.get('name')):p.get('revision') for p in ET.parse(f).findall('project')}
assert projects(sys.argv[1]) == projects(sys.argv[2]), 'manifest revision mismatch'
PY
COMMON="$OKI/kernel_platform/common"
MSM="$OKI/kernel_platform/msm-kernel"
[[ "$(git -C "$COMMON" rev-parse HEAD)" == "$BASE_COMMON" ]]
[[ "$(git -C "$MSM" rev-parse HEAD)" == "$BASE_MSM" ]]
[[ "$(git -C "$OKI" rev-parse HEAD)" == "$BASE_VENDOR" ]]
if [[ "$MODE" == candidate ]]; then
  git -C "$COMMON" fetch --depth=1 "$CANDIDATE_REPO" "$CANDIDATE_COMMON"
  git -C "$COMMON" checkout --detach FETCH_HEAD
  [[ "$(git -C "$COMMON" rev-parse HEAD)" == "$CANDIDATE_COMMON" ]]
fi
# Preserve the existing official vendor build path. No stub Kconfig or boot patch.
for p in "$COMMON" "$MSM"; do
  if ! git -C "$p" tag --points-at HEAD | grep -q '^abogki'; then
    git -C "$p" tag -f abogki500782043 HEAD
  fi
done
git -C "$COMMON" rev-parse HEAD > "$EVIDENCE/common.commit"
git -C "$MSM" rev-parse HEAD > "$EVIDENCE/msm.commit"
git -C "$OKI" rev-parse HEAD > "$EVIDENCE/vendor.commit"
repo manifest -r -o "$EVIDENCE/build-manifest.xml"
./kernel_platform/oplus/build/oplus_build_kernel.sh sun perf 2>&1 | tee "$EVIDENCE/build.log"
IMAGE=""
for p in "$OKI/out/dist/Image" "$OKI/kernel_platform/out/msm-kernel-sun-perf/dist/Image" "$OKI/kernel_platform/out/msm-kernel-sun-perf/Image"; do
  if [[ -s "$p" ]]; then IMAGE="$p"; break; fi
done
[[ -n "$IMAGE" ]] || { echo 'No Image emitted'; exit 1; }
sha256sum "$IMAGE" > "$EVIDENCE/Image.sha256"
if [[ "$MODE" == candidate ]]; then
  python3 "$ROOT/scripts/verify_fusion_v3_p1.py" "$IMAGE" "$ROOT/configs/fusion-v3-p1.fragment" --report "$EVIDENCE/phase1-config.json"
fi
# Preserve ABI and module metadata when emitted, without claiming KMI parity.
find "$OKI/out" "$OKI/kernel_platform/out" -type f \( -name Module.symvers -o -name modules.load -o -name modules.order -o -name 'abi_symbollist*' \) -print 2>/dev/null | sort > "$EVIDENCE/abi-artifact-paths.txt" || true
printf 'Experimental only. No boot, KMI parity or runtime verification. Do not flash.\n' > "$EVIDENCE/DO_NOT_FLASH.txt"
