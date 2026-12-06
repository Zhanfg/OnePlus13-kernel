# Fusion V3 Fullstack (experimental)
Target: PJZ110, 24 GB RAM, 1 TB storage, ColorOS 17. Exact installed build/KMI must be measured before flashing.

## Source baseline
Use the full pinned OnePlus OKI manifest, not the stubbed single-tree workflow.
Reuse this control repository and the existing common fork. Start from the official pinned manifest; do not treat the unresolved legacy common merge as a working baseline. Establish clean build and KMI evidence before selecting a newer ACK/LTS sublevel. Hipuu and WildKernels are patch references, not wholesale merges. Record immutable revisions and licenses for each imported patch.

## Stages
1. Official full OKI clean build, verify module CRC/ABI and F2FS compatibility. Record firmware identity. Target 6.6.163 or a newer compatible security baseline only after backport and ABI review.
2. Resolve experimental VM/container fragment against real Kconfig. Port NTSYNC, check packaging of all m targets. Verify KVM/Gunyah device and a guest, Docker namespaces/cgroups, and independent container smoke tests.
3. HMBIRD and SCX build variants: policy 7 collision means mutually exclusive variants until an explicitly verified ABI redesign. Preserve original scheduler as default. Validate gaming, suspend/resume and vendor modules.
4. Optional public performance patchsets: BBRv3, TCP Brutal, CAKE, PIE, IP_SET, ADIOS, BFQ, NTFS3, BORE, ReKernel, F2FS improvements, ThinLTO/AutoFDO. Apply one patchset per commit, no silent skips.
5. Memory variants: keep ZRAM/writeback as reference. Investigate public RFC memcomp (https://github.com/nakixii/linux/tree/memcomp/android16-6.12) as a separate 6.6 port; its published design is incompatible with ZRAM/zswap coexistence. Sakura's exact SDDC v2/ZMS and proprietary patches are not verified publicly available; independently implement or use licensed equivalents after studying specifications. No byte-identical or performance-equivalence promise. Validate Android LMKD, reclaim, memcg, swap, suspend and IO endurance.
6. Review supported root framework versions and module compatibility separately; KPM optional and disabled by default. All third-party code must have traceable source.
7. Only publish an experimental AK3 after full build, final IKCONFIG check, ABI/module manifest and artifact hashes. Runtime/Stable requires physical-device testing and recovery evidence.

## New artifacts
- configs/fusion-v3-fullstack.fragment: requested VM/container capabilities; not yet wired to the full OKI pipeline.
- scripts/check_fullstack_config.py: check actual final .config, raw Image or AK3, not input fragments. Grouped checks distinguish compile-time support from runtime usability.

## CI
Prefer GitHub hosted public CI for initial reproducible validation; CircleCI is an optional fallback if resources are insufficient. Never use a stub-generated Image as a flashable artifact. CI success is not boot verification. 
