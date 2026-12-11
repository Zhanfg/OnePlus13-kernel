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
