# OEM header-overlay preflight

Run this offline against two existing Git object stores before dispatching
another full OnePlus build. Use the resolved manifest's immutable commit IDs:

```sh
python3 scripts/audit-oem-overlay.py \
  --common-repo /path/to/kernel_platform/common --common-commit "<full common SHA>" \
  --msm-repo /path/to/kernel_platform/msm-kernel --msm-commit "<full msm SHA>"
```

The checker reads commit trees, not the worktree. It inventories the effective
origins of the three known scheduler, hibernation and DMA failure clusters for
the stock vendor wrapper and overlay list. It emits JSON, including each input
blob and origin, even when a known failure or unreviewed input is found.

- **0:** all three groups match the sampled input identities of the
  [official control](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/47683155581).
- **1:** at least one group reproduces the sampled input identities of the
  [failed mixed build](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/47676326793).
- **2:** no known conflict was confirmed, but at least one group or input is
  unknown. Review unknown inputs; do not interpret this as compatible.

Six selected headers came from common; the implementation files and ARM64
Kconfig came from msm. The file roles follow the exact vendor list and wrapper
recorded in the fixture. The failed build applied a separate build-control
patch to preserve msm's `scripts/sorttable.h`; the audited groups and committed
wrapper/overlay-list fingerprint exclude that worktree-only change. Other
wrapper, overlay or worktree changes are not covered. New header or implementation
content requires a reviewed fixture, even if the change is harmless. This tool
does not patch or launch a build, verify all inputs, or establish ColorOS 17
KMI, boot or flash readiness.
