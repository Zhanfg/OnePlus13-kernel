# Charon compatibility planning registry
User-approved design constraints; not wired to CI or active Kconfig. See [canonical plan](https://github.com/Zhanfg/Fusion-Control/blob/main/CHARON_PLAN.md) and [audit](https://github.com/Zhanfg/Fusion-Control/blob/main/COMPATIBILITY.md). Rules distinguish project reports, historical fixture, platform conditions, documented limits and unknowns. A future checker must map feature IDs, scope (build/runtime), exact firmware, and evidence; do not treat all blocking items as universal build exclusions. Preserve version, current manifests, source pins and agent branches.

## Offline evidence: SCHED-001

`python3 scripts/audit-scheduler-config.py final.config --expect hmbird`
(or `--expect sched_ext`) checks only the selector declared in a supplied
final build configuration. It is an opt-in evidence reader, not an active
build rule. It exits 0 for a single observed selection matching any provided
expectation, 1 for both selected or an unexpected single selection, and 2 for
invalid or inconclusive input. An absent selector remains unknown, not disabled.
This does not verify scheduler runtime, source pairing, KMI, or current firmware.

For the pinned OnePlus MSM build scripts, [4K vendor perf](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/msm_kernel_la.bzl#L455-L484)
uses `//common:kernel_aarch64` as its base and [16K vendor perf](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/msm_kernel_16k_la.bzl#L453-L484)
uses `//common:kernel_aarch64_16k`. The [vendor wrapper's target filter](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/build_with_bazel.py#L129-L160)
can select both for `sun perf`, even when only the 4K result is used as
evidence. Building a target directly does not remove its common base or prove
scheduler/source compatibility.
