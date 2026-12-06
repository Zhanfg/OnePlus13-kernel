#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/upstream.lock"
mkdir -p "$ROOT/evidence" "$ROOT/ack"
cd "$ROOT/ack"
repo init -u https://github.com/Zhanfg/OnePlus13-kernel.git -b integration/fusion-v3-upstream-20261206 -m manifests/ack-pinned.xml --no-use-superproject
cmp "$ROOT/manifests/ack-pinned.xml" .repo/manifests/manifests/ack-pinned.xml
repo sync -c --no-clone-bundle --no-tags --optimized-fetch --retry-fetches=2 -j4 2>&1 | tee "$ROOT/evidence/repo-sync.log"
repo manifest -r -o "$ROOT/evidence/resolved.xml"
python3 - "$ROOT/manifests/ack-pinned.xml" "$ROOT/evidence/resolved.xml" <<'CHECK'
import sys, xml.etree.ElementTree as E
def projects(p):
    return {(x.get('path',x.get('name')),x.get('name')):x.get('revision') for x in E.parse(p).findall('project')}
assert projects(sys.argv[1]) == projects(sys.argv[2]), 'pinned source mismatch'
CHECK
test "$(git -C common rev-parse HEAD)" = "$ACK_COMMIT"
make -s -C common kernelversion | tee "$ROOT/evidence/kernelversion.txt"
test "$(cat "$ROOT/evidence/kernelversion.txt")" = "$ACK_VERSION"
tools/bazel run //common:kernel_aarch64_dist -- --dist_dir="$ROOT/dist" 2>&1 | tee "$ROOT/evidence/build.log"
test -s "$ROOT/dist/Image"
sha256sum "$ROOT/dist/Image" > "$ROOT/evidence/Image.sha256"
cp "$ROOT/upstream.lock" "$ROOT/evidence/"
printf 'Pristine ACK baseline only; no vendor/KMI/device verification. Do not flash.
' > "$ROOT/evidence/DO_NOT_FLASH.txt"
