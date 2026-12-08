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
