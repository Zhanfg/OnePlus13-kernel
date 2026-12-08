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
