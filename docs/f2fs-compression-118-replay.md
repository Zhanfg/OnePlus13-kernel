# F2FS compression on the pinned 4K Debug pair

Use the exact archived Images from [stock Debug](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48087134821) and [memory-LZ4 Debug](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48112171080), not any phone image. Verify the Image ZIPs as in [the qdisc replay](builtin-qdisc-118-replay.md), and save their members as `stock-Image` and `lz4-Image`.

```sh
python3 scripts/run-f2fs-compression-118.py <input-dir> <new-output-dir>
```

The host needs `mkfs.f2fs` (tested with Debian trixie f2fs-tools), a static AArch64 compiler and QEMU. The runner checks both Image digests, then formats a new 128 MiB **regular temporary file**, not an existing block device. The guest has no external disk, NIC, or host share. It copies the seed into its new volatile RAM disk, mounts F2FS, and uses the stock per-file compression flag, checked before and after use.

LZO, LZO-RLE, LZ4, LZ4HC (`lz4:9`, read back from the mount), and ZSTD each write a new 256 KiB patterned file. Each file is verified after a final unmount/remount using its stored algorithm and cluster size, nonzero saved-block metadata, and byte-for-byte reads through EOF. The fixture reported 48 saved blocks per mode on both Images. That is evidence of compression for this input only, not a physical-space or performance benchmark. Both guests unmounted and powered off cleanly.

Stock serial SHA-256: `275d5995f53f3dc493d719768da8b62f3480e77a53981d009712d5e0875cea90`; LZ4 serial SHA-256: `aaa87e31466067e4b9ce48fcb84bea21115e964ced9bf4347a598cb916335f7a`. No kernel change, real data partition, phone storage validation or flashing is involved.
