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
  -append "console=ttyAMA0 rdinit=/init zram.num_devices=2 $opt panic=-1" > "$serial" 2>&1
 sha256sum "$serial" > "$serial.sha256"
 python3 - "$serial" "$mode" "$cpus" <<'PY'
import re,sys
from pathlib import Path
log=Path(sys.argv[1]).read_text(errors="replace")
mode=int(sys.argv[2])
enabled=int(mode != 0)
if log.count(f"CHARON_DELTA_MODE lanes={mode}") != 1:
    raise SystemExit("wrong configured read-lane mode")
cpus=int(sys.argv[3])
if len(re.findall(rf"SMP: Total of {cpus} processors activated\.", log)) != 1:
    raise SystemExit("unexpected guest CPU topology")
if re.search(r"CHARON_DELTA_GUEST_FAIL|WARNING:|BUG:|Oops:|possible circular locking|Kernel panic", log):
    raise SystemExit("fixture or kernel diagnostic")
for marker in ("CHARON_DELTA_CONCURRENT_READ_PASS readers=4 reads=256 base_mutations=16", "CHARON_DELTA_IDENTICAL_REFUSED", "CHARON_DELTA_BASE_OVERWRITE_DISCARD_PASS", "CHARON_DELTA_RESET_EMPTY", "CHARON_DELTA_GUEST_PASS", "reboot: Power down"):
    if log.count(marker) != 1:
        raise SystemExit("missing fixture marker: " + marker)
rows=re.findall(r"^CHARON_DELTA_RECORD enabled=([01]) base=(\d+) before=(\d+) after=(\d+) exact=1\r?$",log,re.M)
if len(rows)!=2:
    raise SystemExit("missing exact record and reset comparisons")
for armed,base,before,after in (tuple(map(int,p)) for p in rows):
    if armed!=enabled or not base or not before>base or after!=(base if enabled else before):
        raise SystemExit("unexpected independent zsmalloc payload accounting")
print(rows)
costs = re.findall(r"^CHARON_DELTA_ACCOUNT phase=(\w+) zpool=(\d+) context=(\d+) read=(\d+) base=(\d+) record=(\d+) tfm=(\d+) encoder=(\d+) owned=(\d+)\r?$", log, re.M)
if [i[0] for i in costs] != ["baseline", "live", "released", "reset"]:
    raise SystemExit("missing allocation snapshots")
for phase, *nums in costs:
    pool, ctx, read, base, record, tfm, encoder, total = map(int, nums)
    active = enabled and phase in ("live", "released")
    if pool % 4096 or total != ctx+read+base+record+tfm+encoder:
        raise SystemExit("inconsistent backing-page or lower-bound report")
    if active and (not ctx or read != 4096 * mode or tfm or encoder):
        raise SystemExit("missing decoder scratch or lingering encoder/transform")
    if (active and phase == "live") != bool(base and record) or (phase == "released" and (base or record)) or (not active and total):
        raise SystemExit("retained/missing base or record charge")
print(costs)
for count in (8, 16, 24, 32):
    for token in ("ROLLBACK", "LIFETIME"):
        if log.count(f"CHARON_MULTI_{token} n={count} exact=1") != 1:
            raise SystemExit(f"missing exact {token} for {count}")
    rows = re.findall(rf"^CHARON_MULTI_RECORD n={count} enabled=([01]) base=(\d+) before=(\d+) after=(\d+) exact=1\r?$", log, re.M)
    if len(rows) != 1:
        raise SystemExit("missing exact group payload")
    mode, base, before, after = map(int, rows[0])
    if mode != enabled or not before > base > 0 or after != (base if enabled else before):
        raise SystemExit("unexpected group payload trace")
    ledger = re.findall(rf"^CHARON_MULTI_ACCOUNT n={count} phase=(\w+) zpool=(\d+) context=(\d+) read=(\d+) base=(\d+) record=(\d+) tfm=(\d+) encoder=(\d+) owned=(\d+)\r?$", log, re.M)
    if [r[0] for r in ledger] != ["baseline", "rollback", "live", "released", "reset"]:
        raise SystemExit("missing group allocation checkpoints")
    for phase, *nums in ledger:
        zpool, ctx, read, base, record, tfm, encoder, total = map(int, nums)
        live = enabled and phase == "live"
        service = enabled and phase in ("live", "released")
        if zpool % 4096 or total != ctx + read + base + record + tfm + encoder:
            raise SystemExit("invalid group charge")
        if (service and (not ctx or read != 4096 * mode or tfm or encoder)) or (not service and total):
            raise SystemExit("wrong group workspace lifetime")
        if bool(base and record) != bool(live) or (not live and (base or record)):
            raise SystemExit("wrong group record lifetime")
        if phase in ("baseline", "released", "reset") and zpool:
            raise SystemExit("unexpected remaining backing pages")
    samples = re.findall(rf"^CHARON_MULTI_LATENCY n={count} round=(\d+) samples=(\d+) p50_ns=(\d+) p95_ns=(\d+) p99_ns=(\d+)\r?$", log, re.M)
    if [int(r[0]) for r in samples] != [1, 2, 3]:
        raise SystemExit("missing latency rounds")
    for _, total, p50, p95, p99 in (tuple(map(int, r)) for r in samples):
        if total != 512 or not 0 < p50 <= p95 <= p99:
            raise SystemExit("invalid read latency sample")
    print(f"validated n={count} ledger", ledger)
    print(f"validated n={count} latency", samples)
PY
}
run 2 0
run 2 1
run 8 0
run 8 1
run 8 2
printf '%s\n' 'No-swap Delta scratch fixture only. Compressed zsmalloc payload excludes its separate record/base/workspace allocations. No cross-application sharing, physical memory savings, OEM, or hardware claim.' > "$e/runtime-scope.txt"
