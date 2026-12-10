# PJZ110 stock evidence intake (offline)

Use only exact target ColorOS 17 CN01 firmware, verified independently from an official source. This tool does not verify OTA/AVB authenticity, inspect a connected phone, load any module or grant permission to flash. Firmware identity supplied on the command line is an assertion, not original source evidence.

Prepare a local folder with `vendor_boot/` (extracted vendor ramdisk modules), `vendor_dlkm/` and `system_dlkm/` (actual extracted module roots). Keep exact basenames and branches, including hyphen versus underscore, and accompanying `modules.*` files. Do not follow symlinks in an untrusted extraction. Both uncompressed AArch64 module bytes and raw index text are hashed. Compressed modules take a separate evidence path; do not silently omit them or replace them with edited bytes. Keep same-build stock DT, vbmeta provenance and its original signed package separately. Do not export unrelated user data or account credentials.

```sh
python3 scripts/collect-pjz110-stock-module-evidence.py \
  --root /path/to/extracted-stock \
  --build 'PJZ110_17.0.1.202(CN01)' --fingerprint '<full exact stock fingerprint>' \
  > stock-module-evidence.json
```

The value in the example is the historical target hint; use the actual intended firmware. Run offline with Python and kmod on a disposable scratch workspace. `modinfo` and `modprobe --show-modversions` only parse each explicit module file, never load it. The JSON contains exact paths, dependency metadata, SHA-256 and per-module CRC requirements; a trailer is not a verified signature. Empty version tables are retained as empty and must not count as compatibility. Keep the result private. Compare claimed file identity against signed OEM provenance before any ABI or provider conclusions.
