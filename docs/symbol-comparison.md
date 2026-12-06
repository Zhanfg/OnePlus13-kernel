# Exported symbol comparison (read-only)

Use the 4K builds’ real `Module.symvers` files and an independently sourced list of required imports, one symbol per line. Keep immutable build/firmware provenance alongside the files. Do not use an empty requirements file or a list generated from the intersection of the inputs; both would hide missing symbols.

```sh
python3 scripts/compare-kmi-symbols.py \
  --reference stock/Module.symvers --candidate fusion/Module.symvers \
  --required required-symbols.txt > symbol-comparison.json
```

Exit 0 means only the selected exports match (CRC, owner, export type and namespace). Exit 1 means a missing export, a difference, or an unusable zero CRC. Exit 2 means missing, ambiguous or malformed input. The report hashes all three inputs for traceability.

Sources: [Linux kbuild module versioning](https://docs.kernel.org/kbuild/modules.html#module-versioning) and [Android ABI monitoring](https://source.android.com/docs/core/architecture/kernel/abi-monitor). A matching report is not Android STG ABI validation, vendor module load validation or ColorOS 17 device acceptance. The official PJZ110 16.0.9.401 control is an older build fixture, not target-device KMI evidence.

## Check CRCs from actual module files

On a Linux host with kmod, run the **read-only** display command against an
already extracted module in the matching firmware. Do not load modules or
collect anything from a device unless separately authorized. Preserve the
firmware build ID, original module hashes and partition provenance alongside
the output; give each dump a unique filename.

```sh
modprobe --show-modversions ./vendor_example.ko > vendor-example.ko.versions
python3 scripts/audit-module-imports.py \
  --candidate fusion/Module.symvers --imports vendor-example.ko.versions \
  > vendor-example-import-audit.json
```

[The kmod implementation](https://github.com/kmod-project/kmod/blob/master/tools/modprobe.c)
reads and prints versioned imports, not ABI layouts. A missing export may be
provided by a different vendor module not present in the supplied table; that
still needs a paired build/load check. No part of this audit checks unversioned
imports, namespaces, vermagic, signatures or device boot.
