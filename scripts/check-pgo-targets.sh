#!/usr/bin/env bash
# Validate host tools, AArch64 kernel code, and ARM compat vDSO code generation.
set -euo pipefail
[[ $# == 1 && -x "$1" ]] || exit 2
for triple in x86_64-unknown-linux-gnu aarch64-unknown-linux-gnu thumbv8a-unknown-linux-gnueabi; do
  printf 'Checking code generation: %s\n' "$triple"
  printf 'int charon_target_probe(void) { return 1; }\n' |
    "$1" --target="$triple" -ffreestanding -x c -c -o /dev/null -
done
