# Official OEM hibernation transplant control

Opt-in build profile `official-hibernate-control` uses the existing pinned
official ColorOS 16 full OEM manifest. Before the vendor header overlay starts,
it applies the same reviewed two-patch sequence in **both** trees:

1. [8dda01582277: PM: hibernate: Don't ignore return from set_memory_ro()](https://github.com/palazik/android_kernel_common_oneplus_sm8750/commit/8dda0158227710702ce09159896ce8ecfe381aee)
2. [b5f87d8493f5: PM: hibernate: Drain trailing zero pages on userspace restore](https://github.com/palazik/android_kernel_common_oneplus_sm8750/commit/b5f87d8493f5407120f5f22a0152aed6bbfc5322)

These are Linux kernel changes under the same GPL-2.0 licensing as the
affected upstream source. The local patch files carry the upstream source
diffs; their digests are pinned in the apply helper. Both input trees,
all four preimages and all eight output blobs are checked. The profile retains
the original scheduler, DMA, firmware and configuration inputs and the
vendor's standard `sun perf` 4K build path. Output upload is evidence only.

This does not change the Charon candidate or certify hibernation runtime,
target firmware KMI, or flash readiness. On abort, discard the disposable
workspace. Do not retry in a partially patched checkout.
