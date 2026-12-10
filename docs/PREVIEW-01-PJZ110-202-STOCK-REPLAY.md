# Preview 01 PJZ110 ColorOS 17 .202 stock-import replay

This offline screen reads the hash-pinned, derived stock inventory from the
private Charon Reference Vault and the candidate OEM workflow's compact
evidence. It does not need the stock OTA, raw kernel, or any module binary.
Keep the Vault private; do not attach the inventory to public Actions.

Inputs:
- Vault `analysis/pjz110-17.0.1.202/portable-abi-evidence.json` at
  `d230d38bacb8afb0bc9b1a936d8e008068d4d3ef`. The reader verifies the whole
  envelope and the compressed/expanded records.
- The original CI ZIP bytes (not repacked), published SHA-256, expected source
  SHA and expected control SHA. The ZIP must contain the staged source lock,
  source/tree/control hashes and actual generated Module.symvers.

```sh
python3 scripts/replay-pjz110-202-stock-abi.py \
  --stock portable-abi-evidence.json --evidence oem-evidence.zip \
  --evidence-sha "$ORIGINAL_ZIP_SHA256" --source "$SOURCE_SHA" --control "$CONTROL_SHA" \
  > stock-import-replay.json
```

Exit 0 passes this static screen only; exit 1 records import/pair blockers;
exit 2 rejects the evidence itself. Candidate kernel CRCs are checked before
stock modular fallback. Equal linked modular records are not proof of the
packaged bytes. Archived stock-provider matches are accepted only for the
same exact previously audited consumer, CRC, unchanged link-table row (or
absence) and unique stock provider identity plus digest. Repeated identical
copies can match as one identity. These checks do not establish load order.
The paired trace iterator must be present as a generated GPL export, but must
not be assigned the stock tracepoint's CRC.

Negative real-data replay: the original 48572900017 evidence has 1,082 stock
module instances and 59,875 versioned import occurrences. 52,905 match
vmlinux, 4,413 match modular link rows, 2,555 have unchanged entries/absence
and a measured stock provider, and 2 remain unresolved. Those two occurrences
are the same missing stock watermark tracepoint; both generated KMI pair
records are absent in this original candidate. Four host tests also passed.

This does not validate actual optional-module bytes, new-export attribution,
trusted signatures, full provider closure, device boot or release. Do not
flash from these inputs. Never convert a missing or wrong CRC into a pass.
