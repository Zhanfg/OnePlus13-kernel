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
 "$root/tests/charon-m02-hotplug-guest.c" -o "$t/root/init"
(cd "$t/root"; printf '%s\n' . ./proc ./sys ./dev ./init | cpio --quiet -o -H newc > "$t/init.cpio")
sha256sum "$image" "$t/init.cpio" > "$e/m02-guest-input.sha256"
run() {
 local cpus="$1" enabled="$2" serial="$e/m02-${1}cpu-${2}.serial"
 local opt=''
 [[ "$enabled" == 0 ]] || opt='charon.kcompressd_fixture=1'
 [[ "$cpus" != 8 ]] || opt="$opt charon_pressure_full=1"
 timeout -k 5 300 qemu-system-aarch64 -machine virt,accel=tcg -cpu cortex-a57 \
  -m 2048M -smp "$cpus" -nodefaults -nic none -display none -monitor none \
  -serial stdio -no-reboot -kernel "$image" -initrd "$t/init.cpio" \
  -append "console=ttyAMA0 rdinit=/init zram.num_devices=1 $opt panic=-1" > "$serial" 2>&1
 sha256sum "$serial" > "$serial.sha256"
 python3 - "$serial" "$enabled" "$cpus" <<'PY'
import re, sys
from pathlib import Path
log = Path(sys.argv[1]).read_text(errors="replace")
enabled = int(sys.argv[2])
if re.search(r"CHARON_M02_GUEST_FAIL|WARNING:|BUG:|Oops:|possible circular locking|Kernel panic", log):
    raise SystemExit("fixture or kernel diagnostic")
if log.count("CHARON_M02_GUEST_PASS") != 1 or log.count("reboot: Power down") != 1:
    raise SystemExit("missing clean shutdown")
cycles = re.findall(r"^CHARON_M02_SWAP_PASS cycle=(\d+) fault_pages=(\d+) swapoff_pages=(\d+) exact=1 read_sectors=(\d+)\r?$", log, re.M)
if [int(c) for c, _, _, _ in cycles] != [1, 2] or any(min(int(f), int(s)) < 32 or int(r) <= 0 for _, f, s, r in cycles):
    raise SystemExit("missing byte-exact real swap/swapon/swapoff cycle")
rows = re.findall(r"^CHARON_M02_TRACE_PASS phase=(\w+) enabled=([01]) lane0=(\d+) lane1=(\d+) completed=(\d+)\r?$", log, re.M)
if [row[0] for row in rows] != (["start", "pressure"] if enabled else ["start"]):
    raise SystemExit("missing phase-specific lane trace")
for phase, *counts in rows:
    armed, lane0, lane1, done = map(int, counts)
    if armed != enabled or (armed and (not lane0 or not lane1 or done != lane0 + lane1)) or (not armed and (lane0 or lane1 or done)):
        raise SystemExit("unexpected worker activity: " + phase)
    print(f"phase={phase} fixture={armed} lane0={lane0} lane1={lane1} completions={done}")
pressure = re.findall(r"^CHARON_M02_PRESSURE_COUNTS writes=(\d+) async=(\d+) sync_full=(\d+)\r?$", log, re.M)
verified = re.findall(r"^CHARON_M02_PRESSURE_PASS workers=8 pages=(\d+) sectors=(\d+) exact=1\r?$", log, re.M)
if len(pressure) != enabled or len(verified) != enabled:
    raise SystemExit("missing real saturation accounting")
if enabled:
    total, queued, full = map(int, pressure[0])
    pages, sectors = map(int, verified[0])
    if not total or pages != total or sectors != pages * 8 or total != queued + full or (sys.argv[3] == "8" and not full):
        raise SystemExit("ZRAM sectors/PSWPOUT/queue/normal synchronous I/O disagree")
races = re.findall(r"^CHARON_M02_HOTPLUG_INFLIGHT_PASS workers=8 pages=2048 overlap=(\d+) exact=1\r?$", log, re.M)
traces = re.findall(r"^CHARON_M02_HOTPLUG_TRACE enter=(\d+) exit=(\d+) jobs=(\d+) busy_end=0 overlap=(\d+)\r?$", log, re.M)
if len(races) != enabled or len(traces) != enabled:
    raise SystemExit("missing completed overlap trial")
if enabled:
    entered, exited, jobs, hits = map(int, traces[0])
    if not entered or entered != exited or not jobs or not hits or hits != int(races[0]):
        raise SystemExit("worker overlap was not demonstrated inside CPU1 transition callbacks")
PY
}
run 2 0  # same Image without the boot-time opt-in
run 2 1
run 8 1
printf '%s\n' 'Isolated guest swap cycles and two-lane workqueue evidence only; only traced CPU1 offline callback overlap, no migration of a specific worker or injected write error, KMI, or hardware claim.' > "$e/runtime-scope.txt"
