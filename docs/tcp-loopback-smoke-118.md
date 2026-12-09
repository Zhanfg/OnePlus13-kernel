# Charon 6.6.118 TCP congestion-control smoke test

This replays the two original 4K Debug Images from the
[stock and memory-LZ4 artifact table](zram-smoke-118.md), with no modules
or new kernel build. Verify the two artifact ZIP digests before extraction.
Only `stock-Image` and `lz4-Image` are needed; the harness checks their
pinned SHA-256 hashes before running QEMU.

```sh
python3 scripts/run-tcp-loopback-118.py ./inputs ./new-tcp-logs
```

The ARM64 `virt` guest gets no NIC, disk, or shared directory. PID 1 sets up
only guest loopback at 127.0.0.1, forks, and drops the test child to UID/GID
65534 with no supplementary groups. The child binds to an ephemeral
IPv4 loopback port and verifies the congestion-control name on both ends of
each connection. It checks CUBIC and BBR with per-socket options and transfers
64 KiB per algorithm across eight bidirectional exchanges with exact byte
verification. New sockets still report the original CUBIC default. No sysctl
is written. Both original Debug Images passed and powered down cleanly in
QEMU 10.0.13 TCG.

This is a functional test of the built-in algorithm registered as `bbr` and
normal TCP transport on loopback. It does not add or identify BBRv3, test
an external network or qdisc, measure throughput or latency, or verify
ColorOS firmware KMI or the OnePlus device.
