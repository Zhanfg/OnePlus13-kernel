# Signed PIE queue: 4K Debug guest replay

Use the two [PIE lab 48248600973 artifacts](https://github.com/Zhanfg/OnePlus13-kernel/actions/runs/48248600973) from commit `9323191e`: evidence ZIP `16257957545`, SHA-256 `e7b67812541311dd59b8206f5a9ad9f1f933f3a6413d254a96e7f7f98dbf7d71`; guest-input ZIP `16258182104`, SHA-256 `a10a5fe8f63773f0d218aa99c97ff565292088e4d114f0f13a658c03cb6b2df2`. Verify ZIP digests and extract separately. Do not flash the research Image.

```sh
python3 scripts/run-cake-qdisc-118.py --pie <guest-input-dir> <new-output-dir>
```

The runner pins both the exact Image and signed module, compiles a static AArch64 init, and uses QEMU ARM64 TCG with no NIC, disk, or shared filesystem. The 4K guest uses normal module-load flags, exercises PIE only on its loopback, checks the exact queue type/handle, 16 datagrams, 1,536 payload bytes, packet count and previous root restoration, then unloads the module normally and powers off. A test run’s serial SHA-256 was `31537b5ca74e81c64778e4af77bc51f50bc237a3db914441fe435ed908846ffd`. Timestamped serial digests are receipts, not deterministic checks.

Against stock Debug `48087134821` the common source and compiler/linker pins match. The effective Image config adds only modular PIE; FQ-PIE remains off. All 16,923 original `Module.symvers` rows (including their CRCs, ownership, export type and namespace) and `modules.builtin` match byte-for-byte. `modules.order` adds only `net/sched/sch_pie.o`. The three additional GPL exports belong to PIE: `pie_drop_early` `0xbefbc581`, `pie_process_dequeue` `0x656ebcec`, and `pie_calculate_probability` `0x6ce9b467`.

Offline PKCS#7 validation used the unique matching X.509 DER in this Image (SHA-256 `1ddae819c28aedb84412299df1de1fdb9a1d3163b3d2a5d4786eb75a5e627a67`); a one-byte offline negative control was rejected. No signing policy, network default or device state changed. This does not establish OEM KMI, queue performance, or ColorOS 17 behavior.
