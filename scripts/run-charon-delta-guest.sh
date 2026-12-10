#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
src="$(realpath "$1")"
e="$(realpath "$2")"
t="$(mktemp -d)"
trap 'rm -rf -- "$t"' EXIT
image="$src/out/arch/arm64/boot/Image"
test -s "$image"
mkdir -p "$t/root"/{proc,sys,dev}
aarch64-linux-gnu-gcc -std=c17 -O2 -Wall -Wextra -Werror -static -pthread \
 "$root/tests/charon-delta-guest.c" -o "$t/root/init"
(cd "$t/root"; printf '%s\n' . ./proc ./sys ./dev ./init | cpio --quiet -o -H newc > "$t/init.cpio")
sha256sum "$image" "$t/init.cpio" > "$e/delta-guest-input.sha256"
run() {
 local cpus="$1" mode="$2" serial="$e/delta-${1}cpu-${2}.serial"
 local opt=''
 [[ "$mode" == 0 ]] || opt='charon_sddc_alias_test=1'
 [[ "$mode" != 2 ]] || opt+=' charon_sddc_dual_read_test=1'
 timeout -k 5 240 qemu-system-aarch64 -machine virt,accel=tcg -cpu cortex-a57 \
  -m 2048M -smp "$cpus" -nodefaults -nic none -display none -monitor none \
  -serial stdio -no-reboot -kernel "$image" -initrd "$t/init.cpio" \
  -append "console=ttyAMA0 rdinit=/init zram.num_devices=2 $opt kunit.enable=1 kunit.filter_glob=charon-sddc-* panic=-1" > "$serial" 2>&1
 sha256sum "$serial" > "$serial.sha256"
 python3 "$root/scripts/audit-charon-delta-guest.py" "$serial" "$mode" "$cpus"
 python3 "$root/scripts/audit-memory-preview-kunit.py" "$serial"
}
run 2 0
run 2 1
run 8 0
run 8 1
run 8 2
printf '%s\n' 'No-swap Delta scratch fixture only. Compressed zsmalloc payload excludes its separate record/base/workspace allocations. No cross-application sharing, physical memory savings, OEM, or hardware claim.' > "$e/runtime-scope.txt"
