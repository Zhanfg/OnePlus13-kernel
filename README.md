# Fusion Kernel OEM refresh

Source fork: https://github.com/Zhanfg/Charon/tree/fusion-v3/oem-6.6.144-candidate
Pinned OnePlusOSS-derived palazik 6.6.144. Old self-developed source and pure ACK are not device baselines.
First audit missing official changes and ACK LTS delta (6.6.144 -> 6.6.163); trial apply in CI without commits or automatic conflict resolution. Exact source locks in upstream.lock.
Official comparison is not a patch to blindly cherry-pick. Four official commits since shared ancestor include F2FS, ABI, vendor hooks, UFS, CFI, and large January 2026 GKI sync. Latest official commit alone has 79,062 changed lines per API stats. Reconcile vendor-specific changes independently.
6.12: palazik 6.12.23 d9053b907db4bb5da938e9cf947d0ae32302ceaf is a stock synchronization for CPH2745/2747/2749 and PLK110, not PJZ110; 6.12.90 8dd99e80d87323b1443ecce235f277066b66735c resolves every conflict to Google GKI and keeps 6.6.142 only as merge ancestor. 6.12.23 test CI runs 29354511678 and 29355221684 succeeded but do not establish device boot/ABI. Current artifacts not retrieved. NTSYNC source exists in 6.12; defconfig not shown enabled. Study independently NTSYNC, SCX/EEVDF, Gunyah Trusted VM, ZRAM backends/ioctl, pKVM and newer Android fixes. Do not cross major KMI on production firmware.
Next: inspect audit output; resolve per subsystem, establish complete fresh OnePlus OKI build, compare module ABI and real ColorOS 17 runtime before release. No flashable image yet.

## Branch policy

Main is the current control plane. See [branch inventory](BRANCHES.md) for archived releases, open PRs, duplicate references and earlier methods. Full audit is manually dispatched; lightweight preflight runs on main. No source build is represented as stable.

## Version

Current development version: **0.1.0-dev**. No release. See [VERSIONING.md](VERSIONING.md).

## Compare official OEM build evidence

Verify each downloaded GitHub Actions ZIP against its published SHA-256 before
extracting. Then compare the baseline `official-control` against an official
hibernation, DMA, or combined diagnostic:

```sh
python3 scripts/compare-build-evidence.py --official-transplants baseline-dir transplant-dir
```

This verifies the pinned ColorOS 16 manifest, 4K dist evidence, and required
replay digests. It compares the final config (allowing only the expected DMA
selector), the full export-table bytes, and the module-load list. Exit codes: 0
matches, 1 differs, 2 invalid or missing evidence. This does not verify the ZIP
or Image itself or establish device compatibility. The existing default
comparison still targets isolated Charon common builds.
