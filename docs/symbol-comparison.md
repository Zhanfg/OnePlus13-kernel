# Exported symbol comparison (read-only)

Use the 4K builds’ real `Module.symvers` files and an independently sourced list of required imports, one symbol per line. Keep immutable build/firmware provenance alongside the files. Do not use an empty requirements file or a list generated from the intersection of the inputs; both would hide missing symbols.

```sh
python3 scripts/compare-kmi-symbols.py \
  --reference stock/Module.symvers --candidate fusion/Module.symvers \
  --required required-symbols.txt > symbol-comparison.json
```

Exit 0 means only the selected exports match (CRC, owner, export type and namespace). Exit 1 means a missing export, a difference, or an unusable zero CRC. Exit 2 means missing, ambiguous or malformed input. The report hashes all three inputs for traceability.

Sources: [Linux kbuild module versioning](https://docs.kernel.org/kbuild/modules.html#module-versioning) and [Android ABI monitoring](https://source.android.com/docs/core/architecture/kernel/abi-monitor). A matching report is not Android STG ABI validation, vendor module load validation or ColorOS 17 device acceptance. The official PJZ110 16.0.9.401 control is an older build fixture, not target-device KMI evidence.
