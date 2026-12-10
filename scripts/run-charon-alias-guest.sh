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
aarch64-linux-gnu-gcc -std=c17 -O2 -Wall -Wextra -Werror -static \
 "$root/tests/charon-alias-guest.c" -o "$t/root/init"
(cd "$t/root"; printf '%s\n' . ./proc ./sys ./dev ./init | cpio --quiet -o -H newc > "$t/init.cpio")
sha256sum "$image" "$t/init.cpio" > "$e/alias-guest-input.sha256"
run() {
 local cpus="$1" enabled="$2" serial="$e/alias-${1}cpu-${2}.serial"
 local opt=''
 [[ "$enabled" == 0 ]] || opt='charon_sddc_alias_test=1'
 timeout -k 5 240 qemu-system-aarch64 -machine virt,accel=tcg -cpu cortex-a57 \
  -m 2048M -smp "$cpus" -nodefaults -nic none -display none -monitor none \
  -serial stdio -no-reboot -kernel "$image" -initrd "$t/init.cpio" \
  -append "console=ttyAMA0 rdinit=/init zram.num_devices=2 $opt panic=-1" > "$serial" 2>&1
 sha256sum "$serial" > "$serial.sha256"
 python3 - "$serial" "$enabled" <<'PY'
import re,sys
from pathlib import Path
log=Path(sys.argv[1]).read_text(errors="replace")
enabled=int(sys.argv[2])
if re.search(r"CHARON_ALIAS_GUEST_FAIL|WARNING:|BUG:|Oops:|possible circular locking|Kernel panic", log):
    raise SystemExit("fixture or kernel diagnostic")
for marker in ("CHARON_ALIAS_MISMATCH_PRESERVED", "CHARON_ALIAS_OVERWRITE_PEER_PRESERVED", "CHARON_ALIAS_REVERSE_RELEASE", "CHARON_ALIAS_RESET_EMPTY", "CHARON_ALIAS_GUEST_PASS", "reboot: Power down"):
    if log.count(marker) != 1:
        raise SystemExit("missing fixture marker: " + marker)
rows=re.findall(r"^CHARON_ALIAS_PAIR enabled=([01]) before=(\d+) after=(\d+)\r?$",log,re.M)
if len(rows)!=3:
    raise SystemExit("missing three exact alias/control comparisons")
for armed,before,after in (tuple(map(int,p)) for p in rows):
    if armed!=enabled or not after or before!=after*(2 if enabled else 1):
        raise SystemExit("unexpected compressed object accounting")
print(rows)
PY
}
run 2 0
run 2 1
run 8 1
printf '%s\n' 'Two-slot no-swap scratch Alias only; no Delta, cross-application sharing, physical-memory percentage, OEM, or hardware claim.' > "$e/runtime-scope.txt"
