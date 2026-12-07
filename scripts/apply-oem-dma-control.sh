#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Only the opt-in control calls this against disposable official worktrees.
set -euo pipefail
if [[ "$#" != 3 ]]; then
  printf 'Usage: %s COMMON MSM EVIDENCE_DIR\n' "$0" >&2
  exit 2
fi
common="$1"
msm="$2"
evidence="$3"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
patch="$root/patches/oem-dma-batched-sync.patch"
prerequisites=("$root/patches/oem-dma-01-cache-macros.patch"
               "$root/patches/oem-dma-02-clean-nosync.patch"
               "$root/patches/oem-dma-03-inval-nosync.patch")
prerequisite_digests=(d187b381b54e65f0564c3661ae2f35c06879aec40708d8f9d609088758181dcb
                      888541c9d3e5ff84a4c5c26327ba86a1da9b4447688b4aaa32c1cecf0e3aa0eb
                      6f6fd777c9e9bbf85f48c00a57645691a3fef7d4ab5a9b2a0f6e86c99f936379)
fixtures="$root/patches/oem-dma-control.blobs.tsv"
adapted="$(mktemp)"
trap 'rm -f -- "$adapted"' EXIT

check() {
  if [[ "$1" != "$2" ]]; then
    printf 'DMA control: %s mismatch (expected %s, observed %s)\n' "$3" "$2" "$1" >&2
    exit 1
  fi
}
check "$(git -C "$common" rev-parse --verify HEAD)" e1b346b6b4f4096eb342ae3684838a942fd6f6c4 "common pin"
check "$(git -C "$msm" rev-parse --verify HEAD)" 6028f47faddaa27700f8dd3a1d83906ea8f27170 "msm pin"
check "$(sha256sum <"$patch" | cut -d' ' -f1)" 805b4fa3b0ec7bd6a18cfa66ac4e7e712db34e38080fbc45aa7fe7afcc54e69c "original patch"
for i in "${!prerequisites[@]}"; do
  check "$(sha256sum <"${prerequisites[i]}" | cut -d' ' -f1)" "${prerequisite_digests[i]}" "prerequisite patch $i"
done
python3 - "$patch" "$adapted" <<'PY'
import sys
from pathlib import Path
original = Path(sys.argv[1]).read_bytes()
context = b" \treturn dma_addr;\n }\n \n"
if not original.endswith(context):
    raise SystemExit("unexpected final SWIOTLB context")
Path(sys.argv[2]).write_bytes(original[:-2] + b" #ifdef CONFIG_SWIOTLB_NONLINEAR\n")
PY
check "$(sha256sum <"$adapted" | cut -d' ' -f1)" ea9d0a43742aa690d56825db43ba521c73a0b742170cc73bb6b4434c88c09493 "msm context variant"

check "$(sha256sum <"$fixtures" | cut -d' ' -f1)" 3405f608f6968811a855675871502aa53bfee91e9bdcb692df1fc8fd99751e14 "blob fixture"

verify_blobs() {
  local phase="$1" side path before after base p value seen=0
  while IFS=$'\t' read -r side path before after; do
    case "$side" in common) base="$common";; msm) base="$msm";; *) return 1;; esac
    case "$path" in arch/arm64/*|drivers/iommu/*|drivers/xen/*|include/linux/*|kernel/dma/*) ;; *) return 1;; esac
    [[ "$path" != *..* && "$before" =~ ^[0-9a-f]{40}$ && "$after" =~ ^[0-9a-f]{40}$ ]] || return 1
    p="$base/$path"
    [[ -f "$p" && ! -L "$p" ]] || return 1
    value="$(git hash-object --no-filters "$p")"
    if [[ "$phase" == input ]]; then
      check "$value" "$before" "$side/$path input"
    else
      check "$value" "$after" "$side/$path output"
    fi
    seen=$((seen + 1))
  done < "$fixtures"
  [[ "$seen" == 28 ]]
}

# Verify all original sources, then both sides of each dependency in order.
verify_blobs input
for prereq in "${prerequisites[@]}"; do
  git -C "$common" apply --check --whitespace=error "$prereq"
  git -C "$msm" apply --check --whitespace=error "$prereq"
  git -C "$common" apply --whitespace=error "$prereq"
  git -C "$msm" apply --whitespace=error "$prereq"
done
git -C "$common" apply --check --whitespace=error "$patch"
git -C "$msm" apply --check --whitespace=error "$adapted"
git -C "$common" apply --whitespace=error "$patch"
git -C "$msm" apply --whitespace=error "$adapted"
verify_blobs output
mkdir -p "$evidence"
{
  printf 'tree\tpath\tbefore\tafter\n'
  cat "$fixtures"
} > "$evidence/dma-transplant-blobs.tsv"
