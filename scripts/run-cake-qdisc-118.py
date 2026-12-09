#!/usr/bin/env python3
"""Replay CAKE smoke on the exact 4K Debug candidate (no external networking)."""

import argparse
import hashlib
import pathlib
import stat
import subprocess
import tempfile


PINS = {
    "Image": (64 << 20, "a4a041df33516c4279f27a57b96f48d17c9451d84c895686d49f5c753ca44e3c"),
    "sch_cake.ko": (4 << 20, "af0571696b6124313a23d0b08f6dc1699fea16431a309317f92f099ea4ea9e3e"),
}
MARKERS = (
    b"CHARON_CAKE_MODULE_LOADED",
    b"CHARON_CAKE_TRAFFIC_PASS packets=16 bytes=1536",
    b"CHARON_CAKE_DETACHED_AND_UNLOADED",
)


def newc_entry(out, name, mode, data=b"", major=0, minor=0):
    name = name.encode("ascii") + b"\x00"
    fields = [0, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(name), 0]
    header = b"070701" + b"".join(f"{v:08x}".encode("ascii") for v in fields) + name
    out.write(header + b"\x00" * (-len(header) % 4))
    out.write(data + b"\x00" * (-len(data) % 4))


def run(args):
    inputs = {}
    for name, (limit, digest) in PINS.items():
        p = args.input_dir / name
        if p.is_symlink() or not p.is_file():
            raise ValueError(f"Expected regular guest input: {p}")
        with p.open("rb") as source:
            data = source.read(limit + 1)
        if len(data) > limit or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Guest input digest rejected: {p}")
        inputs[name] = data
    args.output_dir.mkdir()
    with tempfile.TemporaryDirectory(prefix="charon-cake-118-") as temp:
        tmp = pathlib.Path(temp)
        guest = pathlib.Path(__file__).resolve().parents[1] / "tests/cake-qdisc-smoke-118.c"
        subprocess.run(
            ["aarch64-linux-gnu-gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-static",
             str(guest), "-o", str(tmp / "init")], check=True, timeout=60,
        )
        image = tmp / "Image"
        image.write_bytes(inputs["Image"])
        cpio = tmp / "init.cpio"
        with cpio.open("wb") as out:
            newc_entry(out, "dev", stat.S_IFDIR | 0o755)
            newc_entry(out, "dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
            newc_entry(out, "init", stat.S_IFREG | 0o755, (tmp / "init").read_bytes())
            newc_entry(out, "sch_cake.ko", stat.S_IFREG | 0o400, inputs["sch_cake.ko"])
            newc_entry(out, "TRAILER!!!", 0)
        cmd = ["qemu-system-aarch64"]
        if args.qemu_firmware_dir:
            cmd += ["-L", str(args.qemu_firmware_dir)]
        cmd += ["-machine", "virt,accel=tcg", "-cpu", "cortex-a57", "-m", "768M",
                "-smp", "2", "-nodefaults", "-nic", "none", "-display", "none",
                "-monitor", "none", "-serial", "stdio", "-no-reboot",
                "-kernel", str(image), "-initrd", str(cpio), "-append",
                "console=ttyAMA0 rdinit=/init"]
        log = args.output_dir / "cake.serial"
        with log.open("wb") as out:
            subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, check=True, timeout=60)
        data = log.read_bytes()
        lines = [line for line in data.splitlines() if line.startswith(b"CHARON_CAKE_")]
        if tuple(lines) != MARKERS or b"reboot: Power down" not in data:
            raise ValueError(f"Missing checks or clean shutdown: {log}")
        print(f"CAKE passed; serial_sha256={hashlib.sha256(data).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=pathlib.Path)
    parser.add_argument("output_dir", type=pathlib.Path)
    parser.add_argument("--qemu-firmware-dir", type=pathlib.Path)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"CAKE guest validation failed: {exc}\n")


if __name__ == "__main__":
    main()
