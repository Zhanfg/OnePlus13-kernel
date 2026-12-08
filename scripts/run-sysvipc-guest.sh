#!/usr/bin/env bash
# Run only the isolated 4K SYSVIPC control. Never attach real disks or devices.
set -euo pipefail
[[ $# == 2 ]]
image="$1"
evidence="$2"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
test -s "$image"
test "$(cat "$evidence/build-profile.txt")" = sysvipc-only-kmi-control
for option in ARM64_4K_PAGES BLK_DEV_INITRD SERIAL_AMBA_PL011 SERIAL_AMBA_PL011_CONSOLE SYSVIPC; do
  grep -Fxq "CONFIG_${option}=y" "$evidence/final.config"
done
temp="$(mktemp -d)"
trap 'rm -rf -- "$temp"' EXIT
for source in sysvipc-guest-init sysvipc-smoke; do
  aarch64-linux-gnu-gcc -std=c11 -Wall -Wextra -Werror -O2 -static \
    "$root/tests/$source.c" -o "$temp/$source"
done
python3 "$root/scripts/sysvipc-guest-initramfs.py" "$temp/sysvipc-guest-init" "$temp/sysvipc-smoke" "$temp/initrd"
qemu-system-aarch64 --version > "$evidence/sysvipc-guest-qemu-version.txt"
status=0
timeout --kill-after=5s 120s qemu-system-aarch64 \
  -machine virt,gic-version=3,accel=tcg -cpu max -m 1024 -smp 2 \
  -nodefaults -display none -monitor none -serial stdio -nic none -no-reboot \
  -kernel "$image" -initrd "$temp/initrd" \
  -append 'console=ttyAMA0,115200 earlycon=pl011,0x9000000 loglevel=4 rdinit=/init' \
  > "$temp/serial.log" 2>&1 || status=$?
printf 'qemu_exit=%s\n' "$status" > "$evidence/sysvipc-guest.txt"
tr -d '\r' < "$temp/serial.log" |
  grep -E '^(CHARON_SYSVIPC_GUEST|PASS: SEM_UNDO|FAIL: |SKIP: |qemu-system-aarch64:)|Kernel panic|Failed to execute /init' |
  cut -c1-250 | tail -n 24 >> "$evidence/sysvipc-guest.txt" || true
cat "$evidence/sysvipc-guest.txt"
test "$status" -eq 0
test "$(grep -Ec '^CHARON_SYSVIPC_GUEST begin kernel=[^ ]+ machine=aarch64$' "$evidence/sysvipc-guest.txt")" = 1
test "$(grep -Fxc 'CHARON_SYSVIPC_GUEST result=pass child_exit=0' "$evidence/sysvipc-guest.txt")" = 1
test "$(grep -Fxc 'PASS: SEM_UNDO, CLONE_SYSVSEM and IPC_RMID attachment lifetime' "$evidence/sysvipc-guest.txt")" = 1
