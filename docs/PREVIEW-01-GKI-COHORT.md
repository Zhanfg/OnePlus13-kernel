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
