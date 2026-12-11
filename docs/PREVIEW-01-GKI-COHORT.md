# Preview 01 same-run GKI module cohort capture

The completed Preview 01 raw ZIP only retained ten optional feature
modules. The PJZ110 .202 stock `system_dlkm` modules use a distinct
recorded signer. Eight of those stock modules have versioned imports
outside the candidate's embedded Android GKI access table if treated as
untrusted, including normally loaded Bluetooth. Do not solve this by
changing protection or assuming that a CRC match grants permission.

The full OEM dispatch input `capture_gki_cohort=true` is default-off,
valid only with the existing Preview 01 profile, and changes collection
only. It extracts uniquely named signed AArch64 module files and bounded
text depmod/load indexes from the **same-run** flattened OEM ext4 output.
It uses read-only inode dumps under an unprivileged account, retains
original paths and per-file hashes, and rejects non-regular files,
duplicate names/inodes, unrecognized compressed module files and invalid
module structure. The archive retains no partition image, signing key,
installer or command for modifying a device. It remains NOT-FLASHABLE.

Inspect `gki-cohort/inventory.json` alongside the original Image and lock.
Absent stock roots and absent core indexes are explicit diagnostics, never
a compatibility pass. Extraction checks signature structure only.
Admission still requires cryptographic verification using the candidate
Image's embedded certificate, CRC/provider/dependency closure using actual
files, exact stock boot ordering, and separate OEM/device trust, recovery
and device runtime gates. Do not substitute modules from another signing
run merely because the source SHA matches.

Six unprivileged ext4 cohort fixtures and the four existing optional
extraction fixtures passed. Actual cohort completeness and signatures
remain to be established in CI.

## Offline exact normal-boot closure

Use the original artifact ZIP digests and exact source/control IDs from the
same workflow run, not from a previous successful compilation:

```sh
python3 scripts/audit-preview01-gki-cohort.py \
  --stock portable-abi-evidence.json --bundle raw.zip --evidence evidence.zip \
  --bundle-sha "$RAW_ZIP_SHA256" --evidence-sha "$EVIDENCE_ZIP_SHA256" \
  --source "$CUMULATIVE_SOURCE" --control "$CI_CONTROL" > gki-closure.json
```

The analyzer verifies the archive and Image hashes, source lock,
same-run inventory, and every member's type/size/SHA-256. It compares the
78 measured stock normal system_dlkm root names against the candidate's
actual load/dep indexes. It reports roots never reached by the candidate
list, missing exact dependency rows/files, cycles, and hyphen/underscore
name collisions. It recognizes candidate built-ins separately from files.
This compares offline hard dependencies; it does not verify init order on
a phone, softdep behavior, runtime dynamic loads, cryptographic trust,
full ABI, or whether an update is fit to flash.

## Same-run cryptographic module integrity

Run after obtaining both of the original workflow ZIPs:

```sh
python3 scripts/audit-preview01-gki-cms.py \
  --bundle raw.zip --evidence evidence.zip \
  --bundle-sha "$RAW_ZIP_SHA256" --evidence-sha "$EVIDENCE_ZIP_SHA256" \
  --source "$CUMULATIVE_SOURCE" --control "$CI_CONTROL" > gki-cms.json
```

Verify each original signed payload, not merely the presence of a trailer.
The checker pairs the Image with its same-run inventory, accepts only
detached single-signer CMS, and uses only the matching certificate found
in the hash-verified ARM64 Image. It rejects ambiguous certificates
and records a per-module receipt plus payload-bitflip negative controls.
The host fixtures use throwaway keys and do not validate the real cohort.
A pass establishes candidate signature integrity, not the OEM key chain,
AVB, runtime trust policy, module loading, or readiness to flash.

## Offline module import and provider CRCs

With kmod and readelf installed, run the paired-archive CRC audit:

```sh
python3 scripts/audit-preview01-gki-imports.py \
  --bundle raw.zip --evidence evidence.zip \
  --bundle-sha "$RAW_ZIP_SHA256" --evidence-sha "$EVIDENCE_ZIP_SHA256" \
  --source "$CUMULATIVE_SOURCE" --control "$CI_CONTROL" > gki-imports.json
```

For each captured cohort or required optional module, the audit reads
versioned imports and actual exports from its verified AArch64 ELF bytes.
It requires a unique exact-named packaged provider and matching CRC for
linked module exports, not just a matching Module.symvers row. Where a
consumer has a modules.dep row, it checks reachability to that provider.
An index unavailable for a consumer is counted separately; the exact
normal-boot closure gate is still required. Stock vendor modules retained
outside the supplied artifact, symbol namespace rules and device runtime
remain separate checks. It does not load modules or authorize flashing.

## Retained vendor → candidate GKI boundary (.202)

The offline reviewer can replay the precise run 48677768400 without
fetching the raw archive again. Use the three pinned stock, candidate,
and closure JSON receipts from the reference vault and the compact ZIP.

```sh
python3 scripts/audit-preview01-vendor-system-boundary.py \
  --stock portable-abi-evidence.json --candidate candidate-index.json \
  --closure closure.json --evidence evidence.zip > boundary.json
```

It checks exact filenames and CRC/owner matches against actual GKI
module exports and reports stock normal `vendor_boot`/`vendor_dlkm`
reachability. Repeated root entries already present in stock are recorded,
not treated as new candidate filenames or as proof of multiple insertions.
The run covered all 96 stock GKI basenames with no exact candidate/vendor
filename overlaps. The 23 stock GKI imports matched actual `rfkill.ko` or
`libarc4.ko` bytes. All 14 from the static normal `vendor_dlkm` had indexed
paths; the 9 vendor ramdisk instances were not reached from its normal
load roots. This does not check recovery, runtime mount/init sequence, all
retained vendor providers, symbol namespaces, or device trust.

## Why the compact dist table cannot attest all GKI module exports

The pinned [OnePlus msm_kernel_la.bzl](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/msm_kernel_la.bzl)
defines the 4K perf base as `//common:kernel_aarch64`. It declares a separate
`Module.symvers` for the MSM derivative and flattens both targets into one
distribution with duplicate filenames allowed. It gets the GKI
`system_dlkm` image from the Common base. The [pinned OEM wrapper](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/kernel_platform/build/android/prepare_vendor.sh)
copies the flat dist table to the external-module kernel kit.

Run 48677768400 independently showed separate `sun_perf_dist` and
`sun16k_perf_dist` commands, but its compact artifact retained only one
flat `Module.symvers`, with 11,667 rows. The remaining gap is therefore
target-specific link provenance, not an observed CRC mismatch: all 39
imports found unique matching binary exports and direct depmod edges.
The log does not prove which target's duplicate symvers file won the
flat copy, and no surviving target-specific table can be assumed.

If an otherwise needed full OEM run is approved for this candidate line,
retain the original per-label outputs **before** the flat dist copy:
4K `//common:kernel_aarch64` and `//msm-kernel:sun_perf` in separate
directories. Confirm their configured labels using the exact Bazel
configuration from the 4K invocation, not a recursive glob or a
16K/same-name substitution. Keep the original bytes, output hashes,
page size, source/control/tree and Image hash together. Compare the
independent Common provider rows to the 24 binary export rows without
rewriting the original flat table. Do not dispatch a duplicate full
build solely for this table while independent AVB/device stops remain.

The same run also logged missing `msm-kernel/android/gki_system_dlkm_modules`
reads in legacy wrapper invocations. The normal exact module closure
was independently measured from the actual cohort; neither the warning
nor that closure explains all vendor build consequences. Keep the warning
visible and trace its separate consumer before changing vendor selection.
