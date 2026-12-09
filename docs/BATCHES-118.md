# First three cumulative Common integration candidates
Original immutable import: 2a4726b11594dd57d0779d2685fad5c81e5ed553. This branch remains a research candidate, not a stable release.

- Batch 1: 223a78eb668da4e9d93cfe8f691c4268fc006b5d (tree 57756af6c505f28563985cdc4b84da7bc4baee22)
- Batch 2: 3230643a05dedb0ff8a6ff60697ef067ba9b1b8f (tree 0d35308f540fe744feb0cd65fd8ddc38f0a31704)
- Batch 3: ab4df8735cbb11cb72044bc48949f349ca04c8d1 (tree 2003acda0ecc9a650d179afbefdb939f08047827)

1. LZ4 as ZRAM primary default; existing modular ZRAM/ZSMALLOC, writeback, ZSTD recompression, MGLRU and DAMON preserved. The already-built features are not duplicated. No automatic idle-page policy or device storage writeback configuration.
2. Add TMPFS POSIX ACL (selects XATTR); preserve existing OverlayFS and mount namespace. Previous isolated QEMU regressions show normal access enforcement and copy-up. No user-namespace activation or mount concealment.
3. Add signed optional CAKE and PIE modules; preserve existing BBRv1/CUBIC, FQ/FQ-CoDel, ADIOS (modular), BFQ, Kyber, deadline, F2FS five compressors. No default congestion control or queue/scheduler switch, no FQ-PIE. BBRv3, LZ4KD/LZ4KDS and new I/O policy are not claimed implemented; require separate upstream-port and runtime verification. Do not add unreviewed sources.
Cumulative build matrix pins each exact source revision separately. Existing stock/PGO/ABI jobs remain on original source lock. Only allowed config and export changes pass the automatic comparison against pinned original 16923-export Common baseline; three new PIE GPL exports explicitly checked, no missing/changed original exports, signed optional module checks, unchanged builtins. Cache identities isolate candidate saves; content checks protect restored stock cache. Separate previous isolated guest proofs do not establish combined guest or OEM target KMI validation. No release or flash. Do not auto-promote. After this build, combined QEMU, exact vendor KMI/full OEM and phone acceptance remain required.
