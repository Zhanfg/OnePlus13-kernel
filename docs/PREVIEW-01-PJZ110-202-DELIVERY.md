# Charon 6.6 Preview 01 offline delivery, PJZ110 .202 CN01

**Do not flash. No AK3 or release.** This package is only for inspection.

- Cumulative source `6f1ecdf646e9e19361ef399fe72b3c6805fea82d`,
  source tree `60aa6d86011c27e2c96f74ab6fbcf211cdafc620`,
  full OEM build control `d2d3b15e366e998a2fbccbe020c306ce141ba6a1`.
  [Completed full OEM build](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48657253219).
- [Download verified offline inputs](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48657253219/artifacts/16469172268);
  ZIP SHA-256 `38d5bd4d82b13d8541f7c522b97f8c6261981a8fb5151cbe0222cb2813e10e7b`.
  Actual ARM64 Image (36,801,024 bytes) SHA-256
  `1c3d9cc15872895a57e9c21b6b91b02946def0e820931accb70ef5af2470ca7d`.
  [Build evidence](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48657253219/artifacts/16469471806);
  ZIP SHA-256 `6ca01fdaabd2ec1ede9b7ca3a34c6eea1f3259cec3a2f0314bcf364250f2b975`.

## Built configuration

Clang 18; 4 KiB pages; ordinary LZ4 default for ZRAM; CUBIC TCP default.
Boot/feature changes are not inferred from filenames. Effective config
confirms TMPFS ACL/XATTR and the separate modules:
CAKE, PIE, FQ-PIE, TCP Brutal, IPv6 NAT, IP_SET plus hash-ip/hash-net/xt_set,
and NTFS3 (LZX/XPRESS and POSIX ACL). These aren't claims about default use
or performance on a handset.

The offline archive contains all ten required feature modules. Their bytes
match the same-run inventory and their detached signatures verify against
the certificate embedded in this Image; two altered-module negative
controls reject. This is candidate-local; it is not OEM or device trust.
The 11,638 older OEM link records are unchanged. All 29 new exports are
explained: 27 actual optional-module imports, the stock .202 watermark
tracepoint and its generated Kleaf companion. The exact .202 static stock
replay covers 59,875 versioned references across 1,082 module instances
with no unresolved CRC difference. Separately, no import from the ten
actual feature files went unresolved in the supplied static provider set.

## Remaining admission gates

- Static CRC comparisons are not complete device module-loader acceptance.
  The candidate uses its own build certificate, and Android GKI protection
  remains enabled. The OEM signer and effective stock provider/load
  behavior, and hardware trust/AVB, need separate evidence.
- Restore readiness requires exact PJZ110 .202 CN01 stock boot/vendor_boot/
  init_boot material, accessible recovery, and the device's actual slot.
  [Read-only stock file verification](https://github.com/Zhanfg/Charon-Next/blob/f8bc57b468cf1eb9b50724501b07f5f605252c93/docs/PREVIEW-01-PJZ110-202-GATE.md#recovery-prerequisites-no-flash-authorization)
  can verify the stock bytes, not an attached phone or recovery route.
- No field trial is requested at this stage. Preserve original partitions
  and security settings. No automatic flash or unchecked AK3 assembly.
