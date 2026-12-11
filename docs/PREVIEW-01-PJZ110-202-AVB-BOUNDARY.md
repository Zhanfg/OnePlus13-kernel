# PJZ110 .202 Preview 01: stock AVB and restore boundaries

This is a read-only receipt replay for ColorOS build
`PJZ110_17.0.1.202(CN01)`, not a method to install either candidate.

[Android's AVB design](https://android.googlesource.com/platform/external/avb/+/refs/heads/main/README.md#the-vbmeta-struct)
separates signed content descriptors, chained partition keys, and rollback
state. The observed stock root `vbmeta` has flags zero and contains the
verified stock content descriptor for `system_dlkm`, `vendor_dlkm`,
`init_boot`, and `vendor_boot`. The internally consistent chained stock
`boot` owns its boot content descriptor. Do not assume that the
`vbmeta_system` name means that it owns the `system_dlkm` descriptor.
The declared stock recovery chain was not read from an actual recovery
image. Recorded index locations are not the live device's rollback values.

- **6.6 run 48677768400:** the same-run kernel Image and module files are
  offline inputs, not authenticated boot and system_dlkm partition
  images. Boot-only replacement with the existing stock GKI module set
  is not admitted. A future proposal using the matching cohort in
  system_dlkm would need to account for both boot and system_dlkm
  descriptors and exact same-build restoration scope.
- **6.18 run 48647520532:** both actual boot images differ from stock.
  Their module key verifies candidate module integrity but does not
  establish a device-authorized AVB chain or an alternate supported
  boot procedure.
- **Rollback:** before any device handoff, verify exact stock restore
  bytes for every partition the proposed process would change. A
  boot-only restore is insufficient if system_dlkm was also changed.
  Verify the active slot, stored rollback constraints, and usable
  recovery path independently. This record neither checks a phone nor
  changes a partition, a verification flag, a key, or a bootloader setting.

With the four pinned vault receipts, run:

```sh
python3 scripts/audit-preview01-stock-avb-boundary.py \
  --stock preview01-stock-evidence.json --ota whole-ota-receipt.json \
  --cohort charon66-48677768400-closure.json \
  --next charon-next-48647520532-binary-audit.json > avb-boundary.json
```

A successful exit validates the scope and consistency of already archived
receipts. It is not approval to flash.

## Verify exact local stock restore material

The read-only Linux host checker extends the
[Charon-Next boot-family verifier](https://github.com/Zhanfg/Charon-Next/blob/f8bc57b468cf1eb9b50724501b07f5f605252c93/scripts/verify-pjz110-202-stock-recovery.py).
Use a local directory of unmodified images already extracted from the
exact PJZ110 .202 CN01 OTA:

```sh
python3 scripts/verify-pjz110-202-stock-restore.py /path/to/extracted-stock --scope charon66-paired
python3 scripts/verify-pjz110-202-stock-restore.py /path/to/extracted-stock --scope next-boot-family
```

The paired profile also checks the stock `system_dlkm.img` and
`vbmeta.img`, instead of accepting the earlier three boot-family files
as complete evidence for that proposal. It checks the exact complete
partition hashes, not just an unpacked filesystem or module list.
This is a byte check only: it does not advise changing vbmeta, connect
to a phone, test a live slot or recover a device. Missing or altered
stock inputs fail, and a byte pass never authorizes installation.
