# Built-in FQ and FQ-CoDel Debug replay

Use the digest-pinned Images from [stock Debug 48087134821](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48087134821) (Image ZIP `16181068372`, SHA-256 `a815d49744646ec6a1fc463eb669fc1b858acc946a86e608bf5c02e115111990`) and [memory-LZ4 Debug 48112171080](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48112171080) (Image ZIP `16193772677`, SHA-256 `c111dc1ad7810a9b511ccd39da300f3e74765ca9ebe05207baa55c209b19436e`). Verify the ZIP hashes, then name the respective extracted Images `stock-Image` and `lz4-Image` in the input directory. These archived Debug Images are not flashable deliverables.

```sh
python3 scripts/run-cake-qdisc-118.py --builtins <input-dir> <new-output-dir>
```

The runner rejects incompatible digests before starting QEMU. Its ARM64 4K guest has no disk, host shares, physical or virtual NIC; only loopback is brought up. In each guest, the built-in FQ and FQ-CoDel queues are attached one at a time, each counts 16 isolated UDP datagrams with 1,536 bytes of verified payload, and the previous loopback root kind and handle (or absence) are verified after detach. No modules are bundled or loaded in this mode. CAKE mode remains separate and was regressed with the exact signed Image/module pair using normal load and unload.

Serial log SHA-256 for one run: stock `8ca537da8659f16c65dfe2a7bb6fb5f96ec52277f6e3275e9107924e12e6399b`; LZ4 `3d053fb681070a59e55dda343e43f51007ed25e694d0701df5419a9b20b4bac5`; CAKE replay `df390390405c5c79887a0f056f2832174b7530465b0662d0ba1b23b28941b8e1`. Timestamps make these logs non-identical between replays. This checks queue operation and cleanup, not congestion performance, WAN fairness, ColorOS 17 vendor ABI, or a physical interface. No kernel defaults or policies are changed.
