# Isolated 4K build evidence replay

Download the two `oem-container-build-evidence` artifacts, verify the ZIP
SHA-256 from the Actions artifact metadata, and extract each into a separate
directory. Then run:

```sh
python3 scripts/compare-build-evidence.py old-evidence new-evidence
```

The comparator accepts only the isolated `candidate-common` 4K profile. It
checks each sync marker against its control commit, rehashes the resolved
manifest, final IKCONFIG and text symbol tables, and verifies the embedded
symbol-table checksums. Older archives may not contain the aggregate
`Module.symvers`; the row is then reported as not comparable. It compares
CI-reported Image hashes, not Image bytes (the Image is never archived).
Exit 0 means no difference in the comparable fields, 1 means a difference,
and 2 means invalid evidence. A match neither establishes reproducibility
nor establishes device KMI or runtime support.

When a newer CI run provides `vmlinux-sections.json`, the comparator reports
sizes and hashes for each selected section separately. Those values are
producer-reported, not measured by the comparator from ELF bytes. A section
present in one valid report and absent in the other is a difference. An older
archive without a report leaves all section comparisons unavailable. Invalid
section evidence is not treated as missing. Section equality alone does not
establish Image equality or explain the cause of a difference.
