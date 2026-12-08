# 6.6.118 Common Debug memory evidence

Verify the GitHub Actions ZIP digests against their published SHA-256 values
before extracting, then compare the `stock` / `memory-lz4` Debug evidence:

    python3 scripts/compare-memory-118-debug.py stock-dir memory-lz4-dir

The check validates required config, the exact three LZO-RLE to LZ4 changes
in the embedded/derived configuration, matching common and compiler pins,
and literally identical export tables, module ordering and built-in lists.
The JSON reports if the controls differ. Exit 0 is an expected evidence
comparison, 1 a difference, and 2 missing or invalid evidence. It neither
extracts IKCONFIG from Image nor establishes OEM paired KMI, memory
performance, or device boot. No change to build selection or defaults.

## Full paired OEM lane (separate evidence)

After verifying both ZIPs' published digests, compare the prior pinned
`official-control` evidence against the full `memory-lz4` paired build:

    python3 scripts/compare-build-evidence.py --official-memory-118 official-dir memory-dir

This checks the 35 effective project pins, original OEM defconfig blob,
the one added source declaration, the three expected 4K IKCONFIG changes,
and exported symbols and the module-load list. It does not prove the 16K
configuration, does not read Image bytes, and cannot replace target-firmware
or device testing.
