#!/usr/bin/env python3
"""Replay five F2FS compressor modes on two exact, isolated 4K Debug Images."""
import argparse
import gzip
import hashlib
import pathlib
import re
import stat
import subprocess
import tempfile

PINS = {
    "stock": "e0275542367a80164b19233b030346144c5a1e8c93d9af5905fc5e105aa8d32d",
    "lz4": "4207de09ba5bb8281951e3edb9e8458880fab8a6eef89e86b575bf1a6f862cf8",
}
MODES = (b"lzo", b"lzo-rle", b"lz4", b"lz4hc", b"zstd")
SEED_BYTES = 128 << 20


def newc_entry(out, name, mode, data=b"", major=0, minor=0):
    name = name.encode("ascii") + b"\x00"
    fields = [0, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(name), 0]
    header = b"070701" + b"".join(f"{v:08x}".encode("ascii") for v in fields) + name
    out.write(header + b"\x00" * (-len(header) % 4))
    out.write(data + b"\x00" * (-len(data) % 4))


def run(args):
    images = {}
    for arm, expected in PINS.items():
        image = args.input_dir / (arm + "-Image")
        if image.is_symlink() or not image.is_file():
            raise ValueError(f"Expected regular Image: {image}")
        with image.open("rb") as stream:
            data = stream.read((64 << 20) + 1)
        if len(data) > 64 << 20 or hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Image digest rejected: {image}")
        images[arm] = data
    args.output_dir.mkdir()
    with tempfile.TemporaryDirectory(prefix="charon-f2fs-118-") as temp:
        tmp = pathlib.Path(temp)
        seed = tmp / "seed.f2fs"
        with seed.open("xb") as out:
            out.truncate(SEED_BYTES)
        subprocess.run(
            ["mkfs.f2fs", "-q", "-t", "0", "-r", "-T", "0", "-U",
             "b1d6ba25-4dd4-410b-9c46-eb77b9149420",
             "-O", "extra_attr,compression", str(seed)],
            check=True, timeout=60,
        )
        if seed.stat().st_size != SEED_BYTES:
            raise ValueError("Unexpected F2FS fixture size")
        guest = pathlib.Path(__file__).resolve().parents[1] / "tests/f2fs-compression-smoke-118.c"
        subprocess.run(
            ["aarch64-linux-gnu-gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-static",
             str(guest), "-o", str(tmp / "init")], check=True, timeout=60,
        )
        cpio = tmp / "init.cpio.gz"
        with cpio.open("wb") as outer, gzip.GzipFile(fileobj=outer, mode="wb", mtime=0) as out:
            for n in ("dev", "proc", "scratch"):
                newc_entry(out, n, stat.S_IFDIR | 0o755)
            newc_entry(out, "dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
            newc_entry(out, "dev/ram0", stat.S_IFBLK | 0o600, major=1, minor=0)
            newc_entry(out, "init", stat.S_IFREG | 0o755, (tmp / "init").read_bytes())
            newc_entry(out, "seed.f2fs", stat.S_IFREG | 0o400, seed.read_bytes())
            newc_entry(out, "TRAILER!!!", 0)
        image = tmp / "Image"
        cmd = ["qemu-system-aarch64"]
        if args.qemu_firmware_dir:
            cmd += ["-L", str(args.qemu_firmware_dir)]
        cmd += ["-machine", "virt,accel=tcg", "-cpu", "cortex-a57", "-m", "768M",
                "-smp", "2", "-nodefaults", "-nic", "none", "-display", "none",
                "-monitor", "none", "-serial", "stdio", "-no-reboot",
                "-kernel", str(image), "-initrd", str(cpio), "-append",
                "console=ttyAMA0 rdinit=/init brd.rd_nr=1 brd.rd_size=131072"]
        for arm, data in images.items():
            image.write_bytes(data)
            log = args.output_dir / f"{arm}.serial"
            with log.open("wb") as out:
                subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, check=True, timeout=120)
            data = log.read_bytes()
            lines = [line for line in data.splitlines() if line.startswith(b"CHARON_F2FS_")]
            matched = [re.fullmatch(rb"CHARON_F2FS_PASS ([a-z0-9-]+) bytes=262144 saved_blocks=([0-9]+)", line)
                       for line in lines[:-1]]
            if (not lines or lines[-1] != b"CHARON_F2FS_CLEAN"
                    or any(m is None for m in matched)
                    or tuple(m[1] for m in matched) != MODES
                    or any(not 0 < int(m[2]) < 64 for m in matched)
                    or b"reboot: Power down" not in data):
                raise ValueError(f"Missing compression, remount, or shutdown evidence: {log}")
            print(f"{arm}: five compressors passed; serial_sha256={hashlib.sha256(data).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=pathlib.Path)
    parser.add_argument("output_dir", type=pathlib.Path)
    parser.add_argument("--qemu-firmware-dir", type=pathlib.Path)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"F2FS guest validation failed: {exc}\n")


if __name__ == "__main__":
    main()
