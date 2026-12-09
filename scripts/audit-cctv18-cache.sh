#!/usr/bin/env bash
set -euo pipefail
e="$PWD/cache-evidence"
mkdir -p "$e"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
url='https://github.com/cctv18/public_ccache/releases/download/OPPO-OPlus-Realme-ccache-260724061808/ccache-6.6.118.tar.zst'
curl --fail --show-error --location --retry 3 --proto '=https' "$url" -o "$tmp/cache.tar.zst"
printf '%s  %s\n' 917827cde56033aeccd137643b20c9e1fda96440e1b816004096e369cc88cd2b "$tmp/cache.tar.zst" | sha256sum -c | tee "$e/digest.txt"
# No extraction of executable content or cache configuration; only inventory.
zstd -dc "$tmp/cache.tar.zst" | python3 -c '
import tarfile,sys,pathlib,collections
t=tarfile.open(fileobj=sys.stdin.buffer,mode="r|")
c=collections.Counter(); size=0
for m in t:
 p=pathlib.PurePosixPath(m.name)
 if p.is_absolute() or ".." in p.parts: raise SystemExit("Unsafe archive path")
 if not (m.isfile() or m.isdir()): raise SystemExit("Unexpected non-regular member")
 c["files" if m.isfile() else "directories"]+=1
 if m.isfile():
  size+=m.size
  c["configuration" if p.name=="ccache.conf" else "other"]+=1
  if size>8*1024**3: raise SystemExit("Archive too large")
print(dict(c));print("uncompressed bytes",size)
' | tee "$e/archive-inventory.txt"
ccache --version > "$e/runner-ccache-version.txt"
printf '%s\n' 'Public cache digest verified if this job succeeds. Not imported into trusted OEM build: ccache-ECS, compiler/config and object provenance require compatibility and independent cold-build comparison. No cache hit claim.' > "$e/STATUS.txt"
