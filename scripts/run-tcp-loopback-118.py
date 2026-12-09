#!/usr/bin/env python3
"""Verify per-socket congestion control in isolated, digest-pinned Debug guests."""

import argparse
import hashlib
import pathlib
import stat
import subprocess
import tempfile


PINS = {
    "stock": "e0275542367a80164b19233b030346144c5a1e8c93d9af5905fc5e105aa8d32d",
    "lz4": "4207de09ba5bb8281951e3edb9e8458880fab8a6eef89e86b575bf1a6f862cf8",
}
MARKERS = (
    b"CHARON_TCP_LOOPBACK_PASS cubic bytes=65536",
    b"CHARON_TCP_LOOPBACK_PASS bbr bytes=65536",
    b"CHARON_TCP_DEFAULT_UNCHANGED cubic",
)


def newc_entry(out, name, mode, data=b"", major=0, minor=0):
    name = name.encode("ascii") + b"\x00"
    fields = [0, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(name), 0]
    header = b"070701" + b"".join(f"{v:08x}".encode("ascii") for v in fields) + name
    out.write(header + b"\x00" * (-len(header) % 4))
    out.write(data + b"\x00" * (-len(data) % 4))


def run(input_dir, output_dir, firmware_dir):
    images = {}
    for arm, digest in PINS.items():
        p = input_dir / f"{arm}-Image"
        if p.is_symlink() or not p.is_file():
            raise ValueError(f"Expected regular Image: {p}")
        with p.open("rb") as image_file:
            data = image_file.read((64 << 20) + 1)
        if len(data) > 64 << 20 or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Image rejected: {p}")
        images[arm] = data
    output_dir.mkdir()
    with tempfile.TemporaryDirectory(prefix="charon-loopback-118-") as temp:
        tmp = pathlib.Path(temp)
        guest = pathlib.Path(__file__).resolve().parents[1] / "tests/tcp-loopback-smoke-118.c"
        subprocess.run(
            ["aarch64-linux-gnu-gcc", "-O2", "-Wall", "-Wextra", "-Werror",
             "-static", str(guest), "-o", str(tmp / "init")],
            check=True, timeout=60,
        )
        cpio = tmp / "init.cpio"
        with cpio.open("wb") as out:
            newc_entry(out, "dev", stat.S_IFDIR | 0o755)
            newc_entry(out, "dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
            newc_entry(out, "init", stat.S_IFREG | 0o755, (tmp / "init").read_bytes())
            newc_entry(out, "TRAILER!!!", 0)
        for arm, data in images.items():
            image = tmp / "Image"
            image.write_bytes(data)
            cmd = ["qemu-system-aarch64"]
            if firmware_dir:
                cmd += ["-L", str(firmware_dir)]
            cmd += ["-machine", "virt,accel=tcg", "-cpu", "cortex-a57", "-m", "768M",
                    "-smp", "2", "-nodefaults", "-nic", "none", "-display", "none",
                    "-monitor", "none", "-serial", "stdio", "-no-reboot",
                    "-kernel", str(image), "-initrd", str(cpio), "-append",
                    "console=ttyAMA0 rdinit=/init"]
            log = output_dir / f"{arm}.serial"
            with log.open("wb") as out:
                subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, check=True, timeout=60)
            data = log.read_bytes()
            lines = data.splitlines()
            if (any(lines.count(marker) != 1 for marker in MARKERS)
                    or b"CHARON_TCP_FAIL" in data or b"reboot: Power down" not in data):
                raise ValueError(f"Missing expected network checks or clean shutdown: {log}")
            print(f"{arm}: cubic + bbr passed; serial_sha256={hashlib.sha256(data).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=pathlib.Path)
    parser.add_argument("output_dir", type=pathlib.Path)
    parser.add_argument("--qemu-firmware-dir", type=pathlib.Path)
    args = parser.parse_args()
    try:
        run(args.input_dir, args.output_dir, args.qemu_firmware_dir)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"TCP guest validation failed: {exc}\n")


if __name__ == "__main__":
    main()
