# Combined official OEM hibernation and DMA control

This opt-in, evidence-only build uses the same 35-project pinned ColorOS 16
official manifest and retains the OEM scheduler, wrapper and configuration
checks. It runs the already-tested hibernation series, then the DMA series,
on both common and msm before the vendor wrapper. Those series touch
disjoint file sets. Both emitted replay digests must match the independently
tested runs before the OEM build starts.

Independent controls: [hibernation run 47885950602](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/47885950602)
and [DMA run 47930635550](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/47930635550).
Full validation for this combined profile requires the OEM build and extraction
of the 4K Image IKCONFIG with DMA batching selected. Compare the combined
export table and module-load list against the same official baseline
(run 47701185372) after verifying the archive digest. The combined run is
not a Charon build, a target ColorOS 17 KMI test, or a flashable result.
