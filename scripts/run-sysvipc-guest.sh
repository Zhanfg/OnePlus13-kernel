#!/usr/bin/env bash
# Run only the isolated 4K SYSVIPC control. Never attach real disks or devices.
set -euo pipefail
[[ $# == 2 ]]
image="$1"
evidence="$2"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
test -s "$image"
profile="$(cat "$evidence/build-profile.txt")"
case "$profile" in
  sysvipc-only-kmi-control) modes=(off);;
  sysvipc-task-storage) modes=(off on);;
  *) exit 2;;
esac
for option in ARM64_4K_PAGES BLK_DEV_INITRD SERIAL_AMBA_PL011 SERIAL_AMBA_PL011_CONSOLE SYSVIPC IPC_NS PROC_FS; do
  grep -Fxq "CONFIG_${option}=y" "$evidence/final.config"
done
temp="$(mktemp -d)"
trap 'rm -rf -- "$temp"' EXIT
for source in sysvipc-guest-init sysvipc-smoke sysvipc-namespace; do
  aarch64-linux-gnu-gcc -std=c11 -Wall -Wextra -Werror -O2 -static \
    "$root/tests/$source.c" -o "$temp/$source"
done
python3 "$root/scripts/sysvipc-guest-initramfs.py" "$temp/sysvipc-guest-init" "$temp/sysvipc-smoke" "$temp/sysvipc-namespace" "$temp/initrd"
qemu-system-aarch64 --version > "$evidence/sysvipc-guest-qemu-version.txt"
for padding in "${modes[@]}"; do
  status=0
  report="$evidence/sysvipc-guest.txt"
  cmdline='console=ttyAMA0,115200 earlycon=pl011,0x9000000 loglevel=7 rdinit=/init'
  if [[ "$padding" == on ]]; then
    report="$evidence/sysvipc-guest-vendor-padding.txt"
    cmdline+=' android_arch_task_struct_size=64'
  fi
  timeout --kill-after=5s 120s qemu-system-aarch64 \
    -machine virt,gic-version=3,accel=tcg -cpu max -m 1024 -smp 2 \
    -nodefaults -display none -monitor none -serial stdio -nic none -no-reboot \
    -kernel "$image" -initrd "$temp/initrd" -append "$cmdline" \
    > "$temp/serial.log" 2>&1 || status=$?
  printf 'qemu_exit=%s\n' "$status" > "$report"
  tr -d '\r' < "$temp/serial.log" |
    grep -E '^(CHARON_SYSVIPC_GUEST|PASS: SEM_UNDO|PASS: IPC namespace|FAIL: |SKIP: |qemu-system-aarch64:)|Kernel panic|Failed to execute /init|Charon private SysV IPC storage: vendor padding' |
    cut -c1-250 | tail -n 24 >> "$report" || true
  cat "$report"
  test "$status" -eq 0
  test "$(grep -Ec '^CHARON_SYSVIPC_GUEST begin kernel=[^ ]+ machine=aarch64$' "$report")" = 1
  test "$(grep -Fxc 'CHARON_SYSVIPC_GUEST result=pass child_exit=0' "$report")" = 1
  test "$(grep -Fxc 'PASS: SEM_UNDO, CLONE_SYSVSEM and IPC_RMID attachment lifetime' "$report")" = 1
  test "$(grep -Fxc 'PASS: IPC namespace isolation, switch, deferred removal and last-reference exit' "$report")" = 1
  if [[ "$profile" == sysvipc-task-storage ]]; then
    test "$(grep -c 'Charon private SysV IPC storage: vendor padding' "$report")" = 1
    grep -Eq "Charon private SysV IPC storage: vendor padding $padding$" "$report"
  fi
done
