# Fusion V3 — fresh upstream foundation

2026-12-06. This branch supersedes the previous 6.6.118 candidate as the development baseline. No legacy source patches, configuration or binaries are included in this tree. Previous history is retained solely for audit.

- Current Android Common Kernel: android15-6.6, 6.6.144, pinned commit in upstream.lock.
- Current Linux LTS: v6.6.164, pinned annotated tag and peeled commit.
- Latest publicly available OnePlus 13 vendor source: 6.6.118 family, reference only; not the development baseline.
- Stage A: build pristine ACK with pinned Google Kleaf manifest. Stage B: integrate actual stable commits to 6.6.164, inspect conflicts and test. Stage C: port OnePlus device-specific compatibility from freshly retrieved official source; compare against actual ColorOS 17 firmware module ABI before claiming compatibility. Stage D: add new independent feature groups and Root-independent control.
- No version-string-only update, no blind merge or replacement of vendor modules, no forced flash. A pristine GKI build is not a PJZ110 boot-verified image.
- Stable 6.6.164 source integration is pending, not claimed complete.
- Requirements live in https://github.com/Zhanfg/Fusion-Control/blob/main/IMPLEMENTATION.md.
