#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
src="$(realpath "$1")"
e="$(realpath "$2")"
image="$src/out/arch/arm64/boot/Image"
test -s "$image"
temp="$(mktemp -d)"
trap 'rm -rf -- "$temp"' EXIT
mkdir -p "$temp/initramfs"/{proc,sys,dev}
cat > "$temp/init.c" <<'C'
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/wait.h>
#include <unistd.h>
int main(void) {
    if (getpid()!=1) return 2;
    int failed=1, status;
    if (!mount("proc","/proc","proc",0,0) && !mount("sysfs","/sys","sysfs",0,0)
        && !mount("devtmpfs","/dev","devtmpfs",0,0)) {
        int con=open("/dev/console",O_RDWR|O_CLOEXEC);
        if (con<0) { reboot(RB_POWER_OFF); return 1; }
        for (int fd=0;fd<3;fd++) if (con!=fd && dup2(con,fd)<0) return 1;
        if (con>2) close(con);
        for (int fd=0;fd<3;fd++) if (fcntl(fd,F_SETFD,0)<0) return 1;
        pid_t pid=fork();
        if (!pid) { execl("/shadow-test","shadow-test",(char *)0); _exit(127); }
        if (pid>0 && waitpid(pid,&status,0)==pid && WIFEXITED(status) && !WEXITSTATUS(status)) failed=0;
    }
    puts(failed ? "CHARON_GUEST_FAIL" : "CHARON_GUEST_PASS");
    fflush(NULL);
    reboot(RB_POWER_OFF);
    return 1;
}
C
gcc=aarch64-linux-gnu-gcc
"$gcc" -O2 -Wall -Wextra -Werror -static "$temp/init.c" -o "$temp/initramfs/init"
"$gcc" -std=c17 -O2 -Wall -Wextra -Werror -static -pthread "$src/Documentation/charon/memory/tests/zram-shadow-smoke.c" -o "$temp/initramfs/shadow-test"
(cd "$temp/initramfs"; printf '%s\n' . ./init ./shadow-test ./proc ./sys ./dev | cpio --quiet -o -H newc > "$temp/init.cpio")
sha256sum "$image" "$temp/init.cpio" > "$e/guest-input.sha256"
run_guest() {
local cpus="$1" serial="$2" report="$3" pid
qemu-system-aarch64 -machine virt,accel=tcg -cpu cortex-a57 -m 2048M -smp "$cpus" \
 -nodefaults -nic none -display none -monitor none -serial stdio -no-reboot \
 -kernel "$image" -initrd "$temp/init.cpio" \
 -append 'console=ttyAMA0 rdinit=/init debugfs=on kunit.enable=1 kunit.filter_glob=charon* charon_sddc_test=1 brd.rd_nr=1 brd.rd_size=2048' \
 > "$serial" 2>&1 &
pid=$!
if ! timeout 300 bash -c 'while kill -0 "$1" 2>/dev/null; do sleep 1; done' _ "$pid"; then
 kill "$pid" 2>/dev/null || true
 wait "$pid" || true
 exit 124
fi
wait "$pid"
python3 - "$serial" <<'PY'
import re, sys
from pathlib import Path
log=Path(sys.argv[1]).read_text(errors="replace")
for name in ("charon-sddc-pool", "charon-sddc-record", "charon_zram_shadow"):
    if len(re.findall(r"\bok\s+\d+\s+(?:-\s+)?"+re.escape(name)+r"\s*$",log,re.M)) != 1:
        raise SystemExit("missing suite PASS: "+name)
if re.search(r"\bnot ok\b|CHARON_(?:GUEST|SDDC_SHADOW|SDDC_SWAP|SDDC_OWNER(?:_RETIRE)?|NATIVE_RECOMP)_FAIL|Kernel panic",log):
    raise SystemExit("guest failure in serial evidence")
for marker in ("CHARON_RECOMP_WINDOW_PASS","CHARON_NATIVE_RECOMP_MATRIX_PASS","CHARON_NATIVE_RECOMP_PASS","CHARON_SDDC_OWNER_RETIRE_PASS","CHARON_SDDC_OWNER_PASS","CHARON_SDDC_SWAP_PASS","CHARON_SDDC_SHADOW_PASS","CHARON_GUEST_PASS","reboot: Power down"):
    if marker not in log:
        raise SystemExit("missing "+marker)
if not re.search(r"^CHARON_RECOMP_CONCURRENT_PASS read_ops=[1-9][0-9]* write_ops=[1-9][0-9]*\s*$", log, re.M):
    raise SystemExit("missing positive concurrent I/O evidence")
m = re.search(r"^CHARON_RECOMP_INTERRUPT_PASS before=([0-9]+) partial=([0-9]+) final=([0-9]+)\s*$", log, re.M)
if not m or not int(m[1]) > int(m[2]) > int(m[3]) > 0:
    raise SystemExit("missing verified partial and resumed recompression")
m = re.search(r"^CHARON_RECOMP_AGE_PASS before=([0-9]+) fresh=([0-9]+) old=([0-9]+) final=([0-9]+)\s*$", log, re.M)
if not m or not int(m[1]) == int(m[2]) > int(m[3]) > int(m[4]) > 0:
    raise SystemExit("missing fresh refusal and aged window evidence")
m = re.search(r"^CHARON_META_ACCOUNT_PASS table=([0-9]+) pool=([0-9]+) stamp=([0-9]+) slab=([0-9]+) queue_subset=([0-9]+) scratch=([0-9]+)\s*$", log, re.M)
if not m:
    raise SystemExit("missing metadata accounting evidence")
table, pool, stamp, slab, queue, scratch = map(int, m.groups())
if table != 4096 * 24 or stamp != 4096 * 8 or scratch != 4096 or not 0 < queue <= slab or not pool or pool % scratch:
    raise SystemExit("inconsistent metadata backing evidence")
if log.count("CHARON_ENCRYPTED_WRITEBACK_PASS blocks=1 reads=1 writes=1") != 1:
    raise SystemExit("missing encrypted native writeback evidence")
if "CHARON_ENCRYPTED_WRITEBACK_FAIL" in log:
    raise SystemExit("guest reported encrypted writeback failure")
if not re.search(r"^\[.*?\]\s+ok\s+[0-9]+\s+zram_wb_reference_test\s*$", log, re.M):
    raise SystemExit("missing KUnit backing-reference outcome")
if not re.search(r"^\[.*?\]\s+ok\s+[0-9]+\s+zram_wb_frame_test\s*$", log, re.M):
    raise SystemExit("missing KUnit frame integrity test")
if not re.search(r"^\[.*?\]\s+ok\s+[0-9]+\s+zram_wb_packed_layout_test\s*$", log, re.M):
    raise SystemExit("missing packed writeback layout KUnit outcome")
if not re.search(r"^\[.*?\]\s+ok\s+[0-9]+\s+zram_wb_packed_ownership_test\s*$", log, re.M):
    raise SystemExit("missing packed backing ownership KUnit outcome")
if not re.search(r"^\[.*?\]\s+ok\s+[0-9]+\s+zram_wb_packed_revalidate_test\s*$", log, re.M):
    raise SystemExit("missing packed slot revalidation KUnit outcome")
if not re.search(r"^\[.*?\]\s+ok\s+[0-9]+\s+zram_wb_owner_tag_test\s*$", log, re.M):
    raise SystemExit("missing generation-bound owner tag KUnit outcome")
if not re.search(r"^\[.*?\]\s+ok\s+[0-9]+\s+zram_wb_decode_dispatch_test\s*$", log, re.M):
    raise SystemExit("missing packed and legacy read format dispatch KUnit outcome")
if log.count("CHARON_PACKED_WRITEBACK_PASS slots=2 physical_writes=1 exact_readback=1 final_release=1") != 1:
    raise SystemExit("missing packed writeback on the isolated encrypted RAM fixture")
if log.count("CHARON_PACKED_OVERFLOW_PASS resident_slots=2 extra_writes=0 exact_readback=1") != 1:
    raise SystemExit("missing packed overflow refusal and rollback evidence")
if log.count("CHARON_PACKED_BIO_ERROR_PASS consumed=1 reserved_blocks=0 exact_readback=1 retry=1") != 1:
    raise SystemExit("missing scoped block-layer write failure, rollback and retry evidence")
if log.count("CHARON_PACKED_PEER_PASS exact_reads=64 physical_writes=1 retained_and_freed=1") != 1:
    raise SystemExit("missing exact peer reads and shared lifetime evidence")
if log.count("CHARON_PACKED_CORRUPTION_PASS rejected_reads=2 healthy_reads=2 final_release=1") != 1:
    raise SystemExit("missing corrupted packed frame rejection, recovery and final release evidence")
if log.count("CHARON_PACKED_BATCH_READ_PASS pages=2 backing_reads=1 exact_readback=1 final_release=1") != 1:
    raise SystemExit("missing one-bio packed pair batch read and final release evidence")
if log.count("CHARON_PACKED_BATCH_CONTROLS_PASS mixed_fallback=1 corrupted_batch=1 recovered_batch=1") != 1:
    raise SystemExit("missing exact mixed fallback and batch corruption recovery evidence")
hotplug = re.findall(r"^CHARON_PACKED_HOTPLUG_PASS offline_pairs=(\d+) online_pairs=(\d+) restored=1 exact_readback=1\s*$", log, re.M)
if len(hotplug) != 1 or any(not 4 <= int(n) <= 4096 for n in hotplug[0]):
    raise SystemExit("missing positive exact reads while CPU1 was offline and after recovery")
bench = re.findall(
    r"^CHARON_PACKED_COMPARE_PASS mode=(single|packed) pairs=128 writes_per_pair=([12]) reads_per_pair=2 "
    r"write_p50_ns=(\d+) write_p95_ns=(\d+) write_p99_ns=(\d+) "
    r"read_p50_ns=(\d+) read_p95_ns=(\d+) read_p99_ns=(\d+)\s*$", log, re.M)
if [(row[0], row[1]) for row in bench] != [("single", "2"), ("packed", "1")]:
    raise SystemExit("missing matched packed versus single writeback I/O evidence")
for mode, _, *times in bench:
    a, b, c, d, e, f = map(int, times)
    if not (0 < a <= b <= c and 0 < d <= e <= f):
        raise SystemExit("unordered or invalid latency percentiles: " + mode)
aligned = re.findall(
    r"^CHARON_PACKED_ALIGNED_COMPARE_PASS mode=(single|packed) pairs=128 writes_per_pair=([12]) reads_per_pair=([12]) "
    r"write_p50_ns=(\d+) write_p95_ns=(\d+) write_p99_ns=(\d+) "
    r"read_p50_ns=(\d+) read_p95_ns=(\d+) read_p99_ns=(\d+)\s*$", log, re.M)
if [row[:3] for row in aligned] != [("single", "2", "2"), ("packed", "1", "1")]:
    raise SystemExit("missing equivalent aligned request with two versus one backing I/O")
for mode, _, _, *times in aligned:
    a, b, c, d, e, f = map(int, times)
    if not (0 < a <= b <= c and 0 < d <= e <= f):
        raise SystemExit("unordered or invalid aligned latency percentiles: " + mode)
if log.count("CHARON_SWAP_OWNER_TAGS_PASS sampled=1 root_excluded=1 retired_excluded=1") != 1:
    raise SystemExit("missing swap slot tag observation or negative controls")
if log.count("CHARON_COMPRESSED_WRITEBACK_PASS frame=ZWC1") != 1:
    raise SystemExit("missing encrypted compressed writeback evidence")
if log.count("CHARON_MIXED_WRITEBACK_PASS framed=1 raw=1 reads=3 writes=2") != 1:
    raise SystemExit("missing mixed raw and compressed writeback evidence")
if log.count("CHARON_SECOND_CODEC_WRITEBACK_PASS priority=1 reads=4 writes=3") != 1:
    raise SystemExit("missing verified second compression codec in writeback")
for diagnostic in ("KernelAddressSanitizer initialized (generic)", "Lock dependency validator:"):
    if diagnostic not in log:
        raise SystemExit("diagnostic kernel did not initialize: " + diagnostic)
if re.search(r"BUG:\s+KASAN|possible circular locking dependency|possible recursive locking|"
             r"inconsistent lock state|sleeping function called from invalid context|"
             r"scheduling while atomic|held lock freed|bad unlock balance|"
             r"turning off the locking correctness validator|DEBUG_LOCKS_WARN_ON",
             log, re.I):
    raise SystemExit("sanitizer or locking diagnostic reported a problem")
print("Guest passed with Generic KASAN and the lock dependency validator enabled.")
print("3 ARM64 KUnit suites and scratch-slot shadow, anonymous swap/swapoff and direct MemCG accounting provenance passed.")
PY
sha256sum "$serial" > "$serial.sha256"
python3 "$root/scripts/report-zram-recompression.py" "$serial" --expected-cpus "$cpus" > "$report"
}
run_guest 2 "$e/memory-guest.serial" "$e/recompression.json"
run_guest 8 "$e/memory-guest-8cpu.serial" "$e/recompression-8cpu.json"
printf '%s\n' 'Tested isolated ARM64 guest only; no ABI, Alias/Delta, OEM, or device acceptance.' > "$e/limitations.txt"
