# Charon memory verifier (stage 1)

This replay runs only in an ARM64 QEMU guest with 4 KiB pages, no attached
storage, no host filesystem shares, no network and no active guest swap. The
generated initramfs creates a fresh ZRAM block device with `hot_add`.
The test binary refuses normal user-space invocation. Do not install it as
the boot init on a phone or a non-disposable OS.

Copy a trusted CI Image and, for modular builds, the matching unmodified
`zsmalloc.ko` / `zram.ko` into an otherwise unneeded input directory. Use the
trusted CI evidence to populate `pins.json` with individual file SHA-256
values, using keys `Image`, `zsmalloc.ko` and `zram.ko`; omit built-ins. The
lock identifies artifacts but is not a substitute for trusted provenance.
Module loading uses the guest's normal signing policy. Never calculate this
lock from files of unknown origin and assume they are trusted.

On a host with `qemu-system-aarch64` and the static ARM64 GNU cross toolchain:

```sh
python3 scripts/charon-mem-verify.py ./input ./new-output-directory \
  --pins ./pins.json --expect-compressor lz4
```

Pass requires a byte-exact 32-page mixed workload (same-byte, repeated,
similar and pseudo-random pages), four concurrent workers overwriting
disjoint slots, expected boot-selected compressor, positive SAME accounting,
discard to zero without changing the adjacent slot, reset, device removal,
and clean poweroff. A successful run returns `result.json` with counters
and SHA-256s; `guest.serial` is retained for diagnosis. An assertion or timeout
does not produce a success report.

This does not enable swap or writeback, measure physical savings, test
same-slot concurrency, or establish SDDC Alias/Delta, LZ4KDS, fault injection,
KUnit, full OEM ABI or Android device readiness. The existing separate
`run-zram-smoke-118.py` covers a guest RAM-backed writeback and recompression
fixture.
