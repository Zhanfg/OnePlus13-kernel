# Official 4K static-task SYSVIPC source fixture

Evidence-only source adaptation of [Charon ce530162](https://github.com/Zhanfg/Charon/commit/ce53016284f1d5a8f812a3f2d3f31808f4e0edbd)
(GPL-2.0 source) onto official OnePlusOSS common
`e1b346b6b4f4096eb342ae3684838a942fd6f6c4` and msm
`6028f47faddaa27700f8dd3a1d83906ea8f27170`. Both sides need the
change: the vendor wrapper overlays common headers but uses vendor C and Kconfig.
The fixture is not wired to any build profile, not enabled by default and
does not change either defconfig, manifest or wrapper.

The option is limited to 4K ARM64, static task size and the generic slab
allocator. The original task size, usercopy whitelist, module/security
settings and existing IPC semantics remain the intended invariants. It
does not import Charon's dynamic reservation or touch symbol versions.
The TSV captures input and output blobs for both sides. The patch replayed
without fuzz on the separately fetched files of both precise pins.
Patch SHA-256: `b837b4fb1c8af3e4f6a3d006f3894e98dbe89d2470ef04372b88964579cc6e67`.

Before a diagnostic full OEM build, resolve the actual 4K/16K Kconfig
inputs so the 4K test cannot silently change 16K. Verify exact post-wrapper
source and Image configuration, and compare both exported symbols and
module-loading evidence against the original paired-source build. This
is not a compiler, full KMI, ColorOS 17 device or release result.
