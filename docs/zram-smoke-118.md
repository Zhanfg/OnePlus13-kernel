# Charon 6.6.118 Debug ZRAM smoke check

This is a read-only replay on two existing **Debug** artifacts, not a kernel
build, a firmware module compatibility check, a benchmark, or an instruction to
flash. The QEMU guest has no network, disk or host directory mounts. The harness
checks six SHA-256 pins before it runs QEMU; it passes the modules byte for byte
to the kernel's normal loader, with zero force flags and no policy overrides.

| Local input prefix | Build | Image archive | Symbols and modules archive |
| --- | --- | --- | --- |
| `stock-` | [48087134821](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48087134821) | [16181068372](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48087134821/artifacts/16181068372) | [16181564422](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48087134821/artifacts/16181564422) |
| `lz4-` | [48112171080](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48112171080) | [16193772677](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48112171080/artifacts/16193772677) | [16194571143](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48112171080/artifacts/16194571143) |

Using the archive digests from GitHub, verify each ZIP before reading it.
Recover only `Image` and the two files inside `modules.tar.zst`:
`lib/modules/6.6.118-4k/kernel/mm/zsmalloc.ko` and
`lib/modules/6.6.118-4k/kernel/drivers/block/zram/zram.ko`. Prefix each extracted
filename as shown in the table. This replay does not download or unpack archives.
It requires Python 3, an ARM64 cross compiler with static libc, and QEMU ARM64.

```sh
python3 scripts/run-zram-smoke-118.py ./inputs ./new-logs
```

Each arm boots the original 4K Image with a temporary initramfs. The guest
loads zsmalloc followed by zram, reads the default before any configuration
write, creates a guest-only device node with the device number from sysfs,
and verifies a direct-I/O round trip on 16 nonconstant 4 KiB pages with
nonzero compressed storage. It checks reset and powers off cleanly. It never
writes `comp_algorithm`. Android's `CONFIG_MODULE_SIG_PROTECT` policy is
retained as built; it is not equivalent to universal signature enforcement.
In the initial replay, the four module PKCS#7 signatures were separately
verified against their matching certificates found in the actual Images. Each
also failed verification against the other Image's certificate.

Observed with Debian QEMU 10.0.13, TCG ARM64 `virt`:

| Arm | Default | Result |
| --- | --- | --- |
| Debug stock | `lzo-rle` | 16 direct-I/O pages and reset passed; powered down |
| Debug memory-lz4 | `lz4` | 16 direct-I/O pages and reset passed; powered down |

The official paired ColorOS 16 **full** artifacts and the installed ColorOS 17
vendor modules are outside this replay. It does not establish device ZRAM
performance, integration with ColorOS memory policies, boot or flash readiness.

## Optional guest-only writeback regression

```sh
python3 scripts/run-zram-smoke-118.py ./inputs ./new-writeback-logs --writeback
```

No QEMU drive is attached. This consumes the guest kernel's existing volatile
8 MiB RAM disk, `ram0`, after verifying its sysfs size and device number.
After the standard ZRAM smoke test and reset, each arm sets this RAM disk as
the backing device for a fresh 4 MiB ZRAM instance. The test writes a single
nonconstant 4 KiB page, verifies a zero budget rejects writeback without I/O,
then allows exactly one page of writeback and checks the budget returns to zero.
It reads that page through direct I/O, compares every byte, and verifies the
backing device and counters are cleared by reset.

On the pinned stock and LZ4 Debug artifacts, both arms passed on QEMU ARM64
10.0.13 (TCG). Each `bd_stat` triple (resident backing pages, reads, writes)
progressed from `0 0 0` to `1 0 1` to `1 1 1` and reset to `0 0 0`.
This verifies functional writeback and budgeting in an isolated VM, not storage
latency, real swap behavior, flash wear, live memory policy or phone support.

## Optional idle-page recompression regression

```sh
python3 scripts/run-zram-smoke-118.py ./inputs ./new-recompression-logs --recompress
```

The guest registers ZSTD at priority 1 without changing the primary compressor.
It seeds 16 synthetic patterned pages, verifies an unregistered algorithm is
rejected, and confirms a recompress request leaves unmarked pages unchanged.
After explicit idle marking, the compressed payload must shrink. Another pass
using the same compressor must leave its size unchanged. The test verifies all
bytes through direct I/O and confirms reset releases the compressed data.

In the pinned QEMU ARM64 Debug replay the same 64 KiB of synthetic input
changed from 5,615 to 1,760 compressed bytes with LZO-RLE as primary, and
from 5,216 to 1,760 bytes with LZ4 as primary. These are stored payload bytes
(`mm_stat`), not total allocator memory, throughput, workload gains or device
measurements. Both arms also passed when run sequentially with
`--writeback --recompress` in each guest. No QEMU drive is attached.
