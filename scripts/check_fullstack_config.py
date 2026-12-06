#!/usr/bin/env python3
"""Check the *final* kernel .config or embedded IKCONFIG in Image/AK3.
A pass is compile-time evidence only, not KMI or runtime verification.
"""
import argparse, gzip, pathlib, re, sys, zipfile

GROUPS = {
    "container": "NAMESPACES UTS_NS IPC_NS PID_NS USER_NS NET_NS SYSVIPC POSIX_MQUEUE CGROUPS CGROUP_PIDS CGROUP_SCHED MEMCG CGROUP_BPF VETH BRIDGE BRIDGE_NETFILTER NF_NAT OVERLAY_FS SECCOMP SECCOMP_FILTER DEVTMPFS BINFMT_MISC NETFILTER_XT_MATCH_ADDRTYPE",
    "vm": "VIRTUALIZATION KVM GUNYAH GUNYAH_IRQFD GUNYAH_IOEVENTFD VIRTIO VIRTIO_BLK VIRTIO_NET VIRTIO_PCI VIRTIO_MMIO VIRTIO_FS VHOST VHOST_NET VHOST_VSOCK",
    "windows": "NTSYNC FUTEX FUTEX_PI SYSVIPC",
    "network": "TCP_CONG_BBR TCP_CONG_BBR3 TCP_CONG_BRUTAL NET_SCH_CAKE NET_SCH_PIE IP_SET",
    "storage": "F2FS_FS F2FS_FS_COMPRESSION MQ_IOSCHED_ADIOS IOSCHED_BFQ NTFS3_FS",
}
def read_config(path):
    p = pathlib.Path(path)
    if zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            images = [n for n in z.namelist() if n.rsplit("/", 1)[-1] == "Image"]
            if len(images) != 1:
                raise ValueError("expected exactly one raw Image in AK3")
            data = z.read(images[0])
    else:
        data = p.read_bytes()
    if b"IKCFG_ST" in data:
        a = data.index(b"IKCFG_ST") + 8
        b = data.index(b"IKCFG_ED", a)
        data = gzip.decompress(data[a:b])
    out = {}
    for line in data.decode("utf-8").splitlines():
        m = re.fullmatch(r"CONFIG_(\w+)=(.*)", line)
        if m: out[m[1]] = m[2]
        m = re.fullmatch(r"# CONFIG_(\w+) is not set", line)
        if m: out[m[1]] = "n"
    if not out:
        raise ValueError("no Kconfig entries")
    return out

def main():
    p = argparse.ArgumentParser()
    p.add_argument("artifact")
    p.add_argument("--scheduler", choices=["hmbird", "scx"], required=True)
    p.add_argument("--memory", choices=["zram", "memcomp"], required=True)
    p.add_argument("--groups", nargs="+", choices=list(GROUPS), default=list(GROUPS))
    args = p.parse_args()
    cfg = read_config(args.artifact)
    failures = []
    def check(key, allowed=("y", "m")):
        value = cfg.get(key, "unknown")
        if value not in allowed: failures.append((key,value))
        print(f"{'PASS' if value in allowed else 'FAIL'} CONFIG_{key}={value}")
    for group in args.groups:
        print(f"[{group}]")
        for key in GROUPS[group].split(): check(key)
    check("HMBIRD_SCHED", ("y",) if args.scheduler == "hmbird" else ("n", "unknown"))
    if args.scheduler == "scx":
        check("SCHED_CLASS_EXT", ("y",))
        check("SLIM_SCHED", ("y",))
    else:
        check("SCHED_CLASS_EXT", ("n", "unknown"))
    check("ZRAM", ("y", "m") if args.memory == "zram" else ("n",))
    if args.memory == "memcomp": check("MEMCOMP", ("y",))
    else: check("MEMCOMP", ("n", "unknown"))
    print(f"{len(failures)} failed checks; modules also require packaging and runtime verification")
    return bool(failures)

if __name__ == "__main__":
    sys.exit(main())
