# Preview 01 optional module CRC trace

After the artifact audit, use only the ten exact modules from the **same** verified 4K CI archive. Before extracting, verify the outer SHA and run `audit-preview01-oem.py`: it can report additions, which must not be waived merely because this second tool exists.

```sh
python3 scripts/trace-preview01-export-consumers.py \
  --baseline Verified-ColorOS16/Module.symvers --candidate Verified-Candidate/Module.symvers \
  --module-dir Verified-Inputs/modules --inventory Verified-Inputs/optional-module-inventory.json \
  --lock Verified-Inputs/preview-source-lock.json > optional-export-trace.json
```

The kmod `--show-modversions` and `--show-exports` query modes parse file bytes and never load modules ([kmod source](https://kernel.googlesource.com/pub/scm/utils/kernel/kmod/kmod/+/200c7b32f3442f769f1dcd67f8a9cf549e206214/tools/modprobe.c)). CRCs are compared without treating zero, ambiguous providers or unresolved symbols as matches. The report labels which new vmlinux exports have exact optional consumers and preserves all unexplained additions; exit 1 means the trace is incomplete, not that a vulnerability or boot failure has been proven. No changes to any CRCs, allowlists, system_dlkm content, security checks or tests are made here. This does not prove module load, namespaces/GPL policy, signature trust, runtime behavior, or exact target ColorOS 17 ABI.

## PJZ110 .202 watermark companion

If the exact .202 candidate includes the ACK watermark hook, append
`--stock-pjz110-202 /path/to/portable-abi-evidence.json` before redirecting
the output. Use the pinned private Vault input described in
[the stock replay guide](PREVIEW-01-PJZ110-202-STOCK-REPLAY.md). Keep the
original ColorOS 16 baseline for the full additive export trace; the earlier
Preview 01 table can additionally be used to isolate only the later change.

The helper reruns the stock import audit against the **same** parsed
candidate table, not a previously saved pass. It can explain precisely
two otherwise unrelated entries: the exact deployed .202 tracepoint CRC
matches two stock zram module instances, and the independently generated
trace iterator is its required Kleaf companion, not a claimed stock
import. The pair must be new to the chosen reference; the old rows remain
strictly compared. No generic exemption is introduced for an unexplained
CRC, provider collision, optional module import or unrelated addition.

A host replay on authenticated full-build outputs compared 11,665 earlier
Preview 01 rows against 11,667 hook-candidate rows: zero existing rows
changed and both new rows traced as above. That replay did not use the
ten real optional modules. Their original 27 added exports still require
actual same-run module bytes and consumer attribution.

On the completed [48657253219 candidate](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48657253219),
kmod correctly reported ENODATA for eight signed consumer-only modules.
Only this specific no-data result is accepted, and only after a separate
ELF section check confirms an ordinary symbol/version table and no kernel
export/CRC tables. A real kmod error or inconsistency in ELF metadata still
fails the trace. The eight host tests and the independent actual artifact
scan found 27 exact optional-consumer attributions, the exact .202
tracepoint and its generated companion, with no unresolved module imports.
