#!/usr/bin/env python3
"""Build a minimal deterministic newc initramfs without host device nodes."""
import argparse
from pathlib import Path
import stat


def entry(name, mode, inode, data=b"", rmajor=0, rminor=0):
    name = name.encode("ascii") + b"\0"
    values = (inode, mode, 0, 0, 2 if stat.S_ISDIR(mode) else 1, 0,
              len(data), 0, 0, rmajor, rminor, len(name), 0)
    head = b"070701" + b"".join(f"{v:08x}".encode("ascii") for v in values) + name
    return head + b"\0" * ((-len(head)) % 4) + data + b"\0" * ((-len(data)) % 4)


def archive(init, smoke, namespace):
    return b"".join((
        entry("dev", stat.S_IFDIR | 0o755, 1),
        entry("dev/console", stat.S_IFCHR | 0o600, 2, rmajor=5, rminor=1),
        entry("dev/ttyAMA0", stat.S_IFCHR | 0o600, 3, rmajor=204, rminor=64),
        entry("init", stat.S_IFREG | 0o755, 4, init),
        entry("sysvipc-smoke", stat.S_IFREG | 0o755, 5, smoke),
        entry("proc", stat.S_IFDIR | 0o555, 6),
        entry("sysvipc-namespace", stat.S_IFREG | 0o755, 7, namespace),
        entry("TRAILER!!!", 0, 0),
    ))


def binary(path):
    with path.open("rb") as file:
        data = file.read(4 * 1024 * 1024 + 1)
    if not data.startswith(b"\x7fELF") or len(data) > 4 * 1024 * 1024:
        raise ValueError(f"expected bounded ELF input: {path.name}")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for parameter in ("init", "smoke", "namespace", "output"):
        parser.add_argument(parameter, type=Path)
    args = parser.parse_args()
    args.output.write_bytes(archive(binary(args.init), binary(args.smoke), binary(args.namespace)))
