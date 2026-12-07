# Read-only A/B OTA metadata check

Before using a ZIP as a vendor module fixture, compare metadata against
separately known device/build properties using the local ZIP, not its filename:

```sh
python3 scripts/inspect-ota-metadata.py ota.zip \
  --expect-device '<exact pre-device token>' \
  --expect-incremental '<exact ro.build.version.incremental>' \
  --require-no-source-build
```

An exact `--expect-post-build` fingerprint can also be checked. Retail region
labels and server rollout names need not equal these package fields. The
[AOSP OTA tooling guide](https://source.android.com/docs/core/ota/tools)
describes their provenance and pipe-delimited alternatives.

The output shows what the package *declares*. It reads legacy text metadata
and the A/B magic, not the full payload. It does not verify the OTA signature,
payload digest, actual full-vs-delta operations, device state or module imports.
A build comparison requires a trusted package source, verified package and
partition data, and a separate offline audit of extracted module imports.
No boot or installation decision should be made from this tool's result.
