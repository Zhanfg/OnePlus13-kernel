#!/usr/bin/env python3
"""Read-only exact stock restore bytes for PJZ110 ColorOS 17.0.1.202."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat

BUILD = "PJZ110_17.0.1.202(CN01)"
FINGERPRINT = "OnePlus/PJZ110/OP5D0DL1:17/CP2A.260605.016/V.569eeef-2fa606a-2fc7f15:user/release-keys"
BOOT_FAMILY = {
    "boot.img": (100663296, "18ee822edec1d76ee40cec8c54906c40c64f5925a14a426a3fb4b1dc26abe8f9", b"ANDROID!"),
    "vendor_boot.img": (100663296, "a677f0df854f3dcff37c1930659ed663dd08d67cce6a379955de6ef6d0bea87a", b"VNDRBOOT"),
    "init_boot.img": (8388608, "1cd6f8309f71937c33b16df2f1918bf486ce33f0737dae7aed9fbe592db07043", b"ANDROID!"),
}
PAIRED = {
    **BOOT_FAMILY,
    # The exact whole-partition hash is the gate; do not infer its format
    # from the filesystem of the separate development GKI cohort.
    "system_dlkm.img": (12177408, "9c78d6aabeaba75a4195fc92a39d09a7f718181e8a729d2b5775fd548db9bf44", b""),
    "vbmeta.img": (12288, "20e612d8b22b6c86086f220cf13a75a0f5cd174b8ac2ecfb9082f9646ff0c93b", b"AVB0"),
}
PROFILES = {"charon66-paired": PAIRED, "next-boot-family": BOOT_FAMILY}


def fingerprint(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def inspect(root, name, spec):
    expected_size, expected_digest, magic = spec
    out = {"expected_bytes": expected_size, "expected_sha256": expected_digest}
    try:
        # A symlink is not an image supplied in this folder. A FIFO never blocks the gate.
        fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
    except FileNotFoundError:
        return {**out, "status": "missing"}
    except OSError as e:
        return {**out, "status": "unavailable_or_unsafe", "errno": e.errno}

    with os.fdopen(fd, "rb", buffering=0) as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode):
            return {**out, "status": "not_regular"}
        if before.st_size != expected_size:
            return {**out, "status": "size_mismatch", "observed_bytes": before.st_size}
        left = expected_size
        got_magic = None
        digest = hashlib.sha256()
        try:
            while left:
                chunk = f.read(min(left, 1024*1024))
                if not chunk:
                    return {**out, "status": "short_read"}
                if got_magic is None:
                    got_magic = chunk[:len(magic)]
                digest.update(chunk)
                left -= len(chunk)
            if f.read(1) or fingerprint(os.fstat(f.fileno())) != fingerprint(before):
                return {**out, "status": "changed_during_verification"}
            if fingerprint(os.stat(name, dir_fd=root, follow_symlinks=False)) != fingerprint(before):
                return {**out, "status": "changed_during_verification"}
        except OSError as e:
            return {**out, "status": "read_or_restat_error", "errno": e.errno}

        observed = digest.hexdigest()
        status = ("header_mismatch" if got_magic != magic else
                  "digest_mismatch" if observed != expected_digest else "exact_stock_bytes")
        return {**out, "status": status, "observed_bytes": before.st_size, "observed_sha256": observed}


def verify(root, specs):
    if not specs:
        raise ValueError("stock verification profile permits no files")
    fd = os.open(root, os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        checks = {name: inspect(fd, name, spec) for name, spec in specs.items()}
    finally:
        os.close(fd)
    return {"target_build": BUILD, "reference_fingerprint": FINGERPRINT, "images": checks,
            "offline_stock_image_bytes_verified": all(x["status"] == "exact_stock_bytes" for x in checks.values()),
            "does_not_authorize_partition_writes": True,
            "connected_device_inspected": False, "recovery_path_tested": False, "flashable": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stock_image_folder", type=Path)
    p.add_argument("--scope", choices=tuple(PROFILES), required=True)
    a = p.parse_args()
    try:
        result = verify(a.stock_image_folder, PROFILES[a.scope])
        result["scope"] = a.scope
    except OSError as e:
        p.exit(2, f"Unable to open a real local input folder: {e.strerror}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(not result["offline_stock_image_bytes_verified"])


if __name__ == "__main__":
    raise SystemExit(main())
