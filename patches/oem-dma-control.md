# Official OEM DMA transplant control

The opt-in `official-dma-control` profile reuses the original official
ColorOS 16 manifest. It applies the full GPL-2.0 Linux DMA sync patch
[8d1922d8cb2e](https://github.com/palazik/android_kernel_common_oneplus_sm8750/commit/8d1922d8cb2e2c09ea0e02ae84be9aade3112ad7)
to both source trees, not just the selected headers. The msm version is
derived by changing one post-hunk context line to the existing nonlinear
SWIOTLB conditional. No added or removed line of the upstream diff changes.
The wrapper, original Kconfig inputs, scheduler and hibernation source
are otherwise unchanged.

The helper pins both revisions, patch digests and all 20 pre/post source
blob pairs. The final Image must contain 4K pages and batched DMA sync.
Read the text-only patch replay, configuration and module-symbol evidence
before making any compatibility inference. This is a build diagnostic,
not a DMA runtime test, a Charon build or proof of target firmware KMI.
