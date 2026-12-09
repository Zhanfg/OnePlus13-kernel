# Fast / Debug / Full lanes
Single integration branch, OEM ancestor e1b346b6b4f4096eb342ae3684838a942fd6f6c4.
Fast and Debug use CCTV18's linked-file-complete common snapshot 2a4726b11594dd57d0779d2685fad5c81e5ed553 (11 commits beyond OEM); no additional root/obfuscation patches, no ABI protection removal. "stock" on Fast means unmodified CCTV18 common, not byte-identical OEM. Full uses 35 pinned OEM projects. Toolchain archives fixed to r510928 with published SHA256.
- Fast: parallel downloads, Kbuild Image only, strictly scoped standard ccache with compiler content check, deterministic build metadata, no fake stat/time preload. Cache is ours, not a claim that the imported ECS cache works. Cache key scopes source/toolchain/profile; no unsafe shared object reuse.
- Debug: same configuration/source as Fast, V=1, Image/modules/modules_install, final config and savedefconfig gate, compiler identity, timing, ccache log and stats, build/install logs, symbol files, compressed vmlinux and module tree; always preserve partial text evidence. Not a runtime KASAN/lockdep build; those change ABI and need separate experiments.
- Full: keep existing pinned OEM wrapper and ABI evidence. No release or AK3; all artifacts research only until exact device firmware KMI and boot acceptance.
References (design adaptation, no blind workflow copy):
* CCTV18 fastbuild_6.6.118.yml at 1f68e2c058416a79dcdc5f5052000d8b7d3e7d36: parallel preparation, direct Kbuild.
* Hipuu .github/actions/build-kernel/action.yml at dd31d5a9596718a828a720538334ec00bd5878fd: debug V=1, modules, install logs, vmlinux, Module.symvers, System.map, always upload.
* ox1d3x3 .github/workflows/Build SukiSU_Ultra.yml at 7119151d5e607b1d65d14ab258d244916c492117: staged evidence, config gates, zram module form, build summary.
* Existing public cache inventory verified (run 48081343525); ECS compiler hash bypass identified, remains untrusted until source patch and cold/warm equivalence test. Do not automatically use third-party cached object code.
