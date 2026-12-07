#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Explicit diagnostic on disposable, pinned official common and msm checkouts.
set -euo pipefail
if [[ "$#" != 3 ]]; then
  printf 'Usage: %s COMMON MSM EVIDENCE_DIR\n' "$0" >&2
  exit 2
fi
common="$1"
msm="$2"
evidence="$3"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
p1="$root/patches/oem-hibernate-01-propagate-errors.patch"
p2="$root/patches/oem-hibernate-02-drain-zero-pages.patch"

check() {
  if [[ "$1" != "$2" ]]; then
    printf 'Hibernation control: %s mismatch (expected %s, observed %s)\n' "$3" "$2" "$1" >&2
    exit 1
  fi
}
check "$(git -C "$common" rev-parse --verify HEAD)" e1b346b6b4f4096eb342ae3684838a942fd6f6c4 "common pin"
check "$(git -C "$msm" rev-parse --verify HEAD)" 6028f47faddaa27700f8dd3a1d83906ea8f27170 "msm pin"
check "$(sha256sum <"$p1" | cut -d' ' -f1)" 77585db2203a985d1bce8e940d17d8afea979eecc836586b8feb53e8978e1a45 "patch 1"
check "$(sha256sum <"$p2" | cut -d' ' -f1)" c66107565057e95264ddb9c431ebda8b03ed3edbed2c580308a14f0c2e156527 "patch 2"

files=(power.h snapshot.c swap.c user.c)
before=(331b3681693a5c0ec284d4ff11fa635899586d28 50a15408c3fcadc19d1cf15e40afb2acb43e4007
        b1896346fde159168da56bab18af5409ea6f0ee5 8ce24be24e09207514a2ce55e5974a0e73872101)
after=(4c148e8200cc2c9898c5849c8f69f2b17e31e9db c3ad93fc24e6440a6cbc61a2410487ff7167d8ac
       b8b164d14b3af939ee51ce9a8e439e96e1e53504 f097128b9dbbe993791215c50ebdf13677ba75f3)
sides=("$common" "$msm")
labels=(common msm)
# Validate both originals before changing either tree.
for side in "${!sides[@]}"; do
  for i in "${!files[@]}"; do
    p="kernel/power/${files[i]}"
    f="${sides[side]}/$p"
    [[ -f "$f" && ! -L "$f" ]]
    check "$(git hash-object --no-filters "$f")" "${before[i]}" "${labels[side]}/$p input"
  done
done

lines=()
for side in "${!sides[@]}"; do
  for patch in "$p1" "$p2"; do
    git -C "${sides[side]}" apply --check --whitespace=error "$patch"
    git -C "${sides[side]}" apply --whitespace=error "$patch"
  done
  for i in "${!files[@]}"; do
    p="kernel/power/${files[i]}"
    hash="$(git hash-object --no-filters "${sides[side]}/$p")"
    check "$hash" "${after[i]}" "${labels[side]}/$p output"
    lines+=("$(printf '%s\t%s\t%s\t%s' "${labels[side]}" "$p" "${before[i]}" "$hash")")
  done
done
mkdir -p "$evidence"
{
  printf 'tree\tpath\tbefore\tafter\n'
  printf '%s\n' "${lines[@]}"
} > "$evidence/hibernate-transplant-blobs.tsv"
