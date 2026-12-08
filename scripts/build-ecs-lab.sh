#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
e="$root/cache-lab-evidence"
mkdir -p "$e"
w="$(mktemp -d)"
trap 'rm -rf "$w"' EXIT
sha=4be18dd2caa0679363f46b6b8676ea4f5a881847
git init -q "$w/ecs"
git -C "$w/ecs" remote add origin https://github.com/cctv18/ccache-ECS.git
git -C "$w/ecs" fetch --depth=1 origin "$sha"
git -C "$w/ecs" checkout -q --detach FETCH_HEAD
test "$(git -C "$w/ecs" rev-parse HEAD)" = "$sha"
git -C "$w/ecs" apply --check "$root/tooling/ecs/0001-preserve-compiler-identity.patch"
git -C "$w/ecs" apply "$root/tooling/ecs/0001-preserve-compiler-identity.patch"
git -C "$w/ecs" diff > "$e/ecs-applied.diff"
cmake -S "$w/ecs" -B "$w/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=OFF -DENABLE_DOCUMENTATION=OFF -DHTTP_STORAGE_BACKEND=OFF -DREDIS_STORAGE_BACKEND=OFF 2>&1 | tee "$e/configure.log"
cmake --build "$w/build" --parallel 2 2>&1 | tee "$e/build.log"
test -x "$w/build/ccache"
"$w/build/ccache" --version | tee "$e/ecs-version.txt"
sha256sum "$w/build/ccache" > "$e/ecs.sha256"
python3 "$root/scripts/qualify-cache-118.py" "$(command -v ccache)" "$w/build/ccache" "$e" 2>&1 | tee "$e/qualification.log"
# The tested binary is an experimental CI artifact, never a release or a trusted kernel-cache provider.
mkdir -p "$e/candidate"
cp "$w/build/ccache" "$e/candidate/ccache"
cp "$w/ecs/GPL-3.0.txt" "$w/ecs/LGPL-3.0.txt" "$w/ecs/LICENSE.adoc" "$e/candidate/"
