# Branch inventory and consolidation — 2026-12-06

Main is the current OEM-derived V3 control plane. Legacy files remain accessible at [archived main](https://github.com/Zhanfg/OnePlus13-kernel/tree/archive/legacy-main-20261206). No old source/config/patch/binary is imported into active builds.

| Branch at inventory | Commit | Disposition |
|---|---|---|
| `archive/legacy-main-20261206` | [9ea016b429](https://github.com/Zhanfg/OnePlus13-kernel/commit/9ea016b429e0eb19629002491093619a51e1bbd3) | Historical release or archive; preserve |
| `build/pjz110-16.0.10.501-oki` | [9b3b2f133a](https://github.com/Zhanfg/OnePlus13-kernel/commit/9b3b2f133ae876febc27e2b8839c949d3633aaad) | Historical work; inspect before selectively reimplementing method |
| `chore/organize-project-status-20260729` | [9fbb28d435](https://github.com/Zhanfg/OnePlus13-kernel/commit/9fbb28d435144ccdefdd19fc7cb57112be730dab) | Historical work; inspect before selectively reimplementing method |
| `ci/accelerate-pjz110-oki` | [9b3b2f133a](https://github.com/Zhanfg/OnePlus13-kernel/commit/9b3b2f133ae876febc27e2b8839c949d3633aaad) | Exact duplicate; alias eligible for removal after ref and PR checks; retained target build/pjz110-16.0.10.501-oki |
| `ci/accelerate-pjz110-oki-next` | [b07e6eb2bb](https://github.com/Zhanfg/OnePlus13-kernel/commit/b07e6eb2bbf6d97d7ce89dfa22184898ae1e4575) | Historical work; inspect before selectively reimplementing method |
| `ci/default-github-hosted-ak3` | [a49ff8a927](https://github.com/Zhanfg/OnePlus13-kernel/commit/a49ff8a9274889fe8bfe3cd30e215047d0e665a0) | Historical work; inspect before selectively reimplementing method |
| `ci/hosted-fusion-ak3-20261014` | [fb8490e60b](https://github.com/Zhanfg/OnePlus13-kernel/commit/fb8490e60b6131eaae89835555960395f37eacff) | Historical work; inspect before selectively reimplementing method |
| `ci/launch-op13-fusion-20261014` | [3392f93da1](https://github.com/Zhanfg/OnePlus13-kernel/commit/3392f93da11aa450b639769cd15d5735935de728) | Historical work; inspect before selectively reimplementing method |
| `cursor/fail-closed-build-gates-6e37` | [12059595ef](https://github.com/Zhanfg/OnePlus13-kernel/commit/12059595efe8ae1581ad70225cc295f4cb1bee21) | Historical work; inspect before selectively reimplementing method |
| `docs/android17-103-device-baseline` | [a6196b9aa7](https://github.com/Zhanfg/OnePlus13-kernel/commit/a6196b9aa71f2d05237c26accc2e1f2468cd7c79) | Historical work; inspect before selectively reimplementing method |
| `docs/common-sync-pass1-20260729` | [92ad516b88](https://github.com/Zhanfg/OnePlus13-kernel/commit/92ad516b885287b8d9427e9b4ce2124fc50957c6) | Historical work; inspect before selectively reimplementing method |
| `docs/common-sync-status-16.0.9.401` | [ee350891bf](https://github.com/Zhanfg/OnePlus13-kernel/commit/ee350891bf76aabec79140f8a52b8a7793fc8bf1) | Historical work; inspect before selectively reimplementing method |
| `docs/record-modules-upstream-20260729` | [3f995873b7](https://github.com/Zhanfg/OnePlus13-kernel/commit/3f995873b7a416d6a1b4e6f7b5beb206188daaad) | Historical work; inspect before selectively reimplementing method |
| `docs/upstream-refresh-20260729` | [59577282af](https://github.com/Zhanfg/OnePlus13-kernel/commit/59577282af27ff35c9d6ab23732040bb005d7073) | Historical work; inspect before selectively reimplementing method |
| `fix/fusion-oki-resilient-pinned-sync-20261014` | [ea3607124a](https://github.com/Zhanfg/OnePlus13-kernel/commit/ea3607124a6d9bfc48fb56e9b8fd0b4acff48cbe) | Historical work; inspect before selectively reimplementing method |
| `fix/fusion-v2-provenance-evidence-20261114` | [202939cda0](https://github.com/Zhanfg/OnePlus13-kernel/commit/202939cda0333e674ae1ed1fa03d58f649c70ed1) | Preserve open PR; no wholesale merge |
| `fix/restore-safety-12` | [d3a7224fe8](https://github.com/Zhanfg/OnePlus13-kernel/commit/d3a7224fe8acd8b99a158cd99524610c1acf1b0a) | Historical work; inspect before selectively reimplementing method |
| `fix/susfs-auto-add-mounts-20261002` | [37c95f00c4](https://github.com/Zhanfg/OnePlus13-kernel/commit/37c95f00c42ffdfbe0a3d80d3e935e507512c973) | Historical work; inspect before selectively reimplementing method |
| `integration/fusion-v3-fullstack` | [6434786520](https://github.com/Zhanfg/OnePlus13-kernel/commit/643478652017ffa58eacf822674dbe6526106ef4) | Historical reference; not current build input |
| `integration/fusion-v3-oem-refresh` | [d6719ccb3a](https://github.com/Zhanfg/OnePlus13-kernel/commit/d6719ccb3a778947b506102160390aa60917ba59) | Promoted to main, audit only |
| `integration/fusion-v3-upstream-20261206` | [ddaf27a262](https://github.com/Zhanfg/OnePlus13-kernel/commit/ddaf27a2620cf2c6e84aad08bd87075ce82a6ee3) | Historical reference; not current build input |
| `integration/ksunext-susfs23-no-kpm` | [88f2b267b9](https://github.com/Zhanfg/OnePlus13-kernel/commit/88f2b267b9515422e51f1cca188d017f355a15fc) | Historical work; inspect before selectively reimplementing method |
| `integration/resukisu-susfs23-kpatchnext` | [49cf237d6e](https://github.com/Zhanfg/OnePlus13-kernel/commit/49cf237d6e8cbe437025392aceaa59c4b4c51f81) | Preserve open PR; no wholesale merge |
| `main` | [9ea016b429](https://github.com/Zhanfg/OnePlus13-kernel/commit/9ea016b429e0eb19629002491093619a51e1bbd3) | Superseded snapshot; archive preserved |
| `perf/fusion-v2-cache-pipeline-20261014` | [bdc794e8fa](https://github.com/Zhanfg/OnePlus13-kernel/commit/bdc794e8fae7f5ca7801803e1722ca9add6e8f03) | Historical work; inspect before selectively reimplementing method |
| `release/ak3-verified-fusion-v2-20261014` | [78a061dc8b](https://github.com/Zhanfg/OnePlus13-kernel/commit/78a061dc8b6eefee35a94c182c0412e4f099a5a0) | Historical release or archive; preserve |
| `staging/fusion-v2-config-hardening` | [f94acc0d5b](https://github.com/Zhanfg/OnePlus13-kernel/commit/f94acc0d5b0a8149e8e136a7d96dc030f21e9d0a) | Historical work; inspect before selectively reimplementing method |
| `sync/oneplusoss-oki-20261013` | [171bc613fa](https://github.com/Zhanfg/OnePlus13-kernel/commit/171bc613fa05f7691e39dfeb3920d1dad3490622) | Historical work; inspect before selectively reimplementing method |
| `tmp-ignore` | [88f2b267b9](https://github.com/Zhanfg/OnePlus13-kernel/commit/88f2b267b9515422e51f1cca188d017f355a15fc) | Exact duplicate; alias eligible for removal after ref and PR checks; retained target integration/ksunext-susfs23-no-kpm |

## Other repositories
- [Fusion-V3-Kernel](https://github.com/Zhanfg/Fusion-V3-Kernel): clean OEM source candidate; both existing refs point to the same upstream commit; no unreviewed source merge.
- [Legacy common fork](https://github.com/ZhanfgBuild/android_kernel_common_oneplus_sm8750): preserve existing source branches and open PRs; incompatible legacy baseline is not a V3 build input.
- [Fusion-Control](https://github.com/Zhanfg/Fusion-Control): already one main branch; normative requirements and status.

## Reusable methods, not old materials
- Bounded retry for pinned fetches (legacy perf/fusion-v2-cache-pipeline-20261014).
- Fail-closed patch and negative test patterns (legacy cursor/fail-closed-build-gates-6e37).
- Provenance and failure evidence (legacy fix/fusion-v2-provenance-evidence-20261114); V2-specific mandatory KPatch policy intentionally excluded.
- Keep original archived refs, release tags, and existing open PRs.
