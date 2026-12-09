#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify a digest-pinned ARM64 ZRAM candidate in a disposable QEMU guest."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

PASS = b"CHARON_MEM_VERIFY_PASS pages=32 workers=4 overwrite_rounds=8 discard=1 reset=1 hot_remove=1"
DATA = re.compile(
    rb"CHARON_MEM_VERIFY_DATA compressor=([A-Za-z0-9_-]+) original=(\d+) "
    rb"payload=(\d+) allocated=(\d+) same=(\d+)"
)
LIMITS = {"Image": 64 << 20, "zsmalloc.ko": 4 << 20, "zram.ko": 4 << 20}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_regular(path, max_size):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= max_size:
            raise ValueError(f"not a bounded regular file: {path.name}")
        data = file.read(max_size + 1)
    if not 0 < len(data) <= max_size:
        raise ValueError(f"incorrect file size: {path.name}")
    return data


def locked_inputs(directory, pin_file):
    lock = json.loads(read_regular(pin_file, 4096))
    if (not isinstance(lock, dict) or not {"Image"} <= lock.keys()
            or not lock.keys() <= LIMITS.keys()
            or any(not isinstance(v, str) or re.fullmatch(r"[0-9a-f]{64}", v) is None
                   for v in lock.values())):
        raise ValueError("expected artifact name-to-SHA256 map")
    inputs = {}
    for name, digest in lock.items():
        data = read_regular(directory / name, LIMITS[name])
        if sha256(data) != digest:
            raise ValueError(f"digest mismatch: {name}")
        inputs[name] = data
    return inputs


def newc_entry(file, inode, name, mode, data=b"", major=0, minor=0):
    name = name.encode("ascii") + b"\x00"
    fields = (inode, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(name), 0)
    header = b"070701" + b"".join(f"{v:08x}".encode("ascii") for v in fields) + name
    file.write(header + b"\x00" * (-len(header) % 4))
    file.write(data + b"\x00" * (-len(data) % 4))


def make_initramfs(file, init, inputs):
    entries = [(n, stat.S_IFDIR | 0o755, b"", 0, 0) for n in ("dev", "sys", "proc")]
    entries += [
        ("dev/console", stat.S_IFCHR | 0o600, b"", 5, 1),
        ("init", stat.S_IFREG | 0o755, init, 0, 0),
        ("charon-mem-verify.initramfs", stat.S_IFREG | 0o444, b"guest\n", 0, 0),
    ]
    for name in ("zsmalloc.ko", "zram.ko"):
        if name in inputs:
            entries.append((name, stat.S_IFREG | 0o444, inputs[name], 0, 0))
    entries.append(("TRAILER!!!", 0, b"", 0, 0))
    for inode, entry in enumerate(entries, 1):
        newc_entry(file, inode, *entry)


def qemu_command(image, cpio, firmware):
    command = ["qemu-system-aarch64"]
    if firmware:
        command.extend(["-L", str(firmware)])
    return command + [
        "-machine", "virt,accel=tcg", "-cpu", "cortex-a57", "-m", "768M", "-smp", "2",
        "-nodefaults", "-nic", "none", "-display", "none", "-monitor", "none",
        "-serial", "stdio", "-no-reboot", "-kernel", str(image), "-initrd", str(cpio),
        "-append", "console=ttyAMA0 rdinit=/init -- charon-disposable-guest",
    ]


def verify_serial(serial, expected):
    lines = tuple(line for line in serial.splitlines() if line.startswith(b"CHARON_MEM_VERIFY_"))
    if len(lines) != 2 or lines[1] != PASS or b"reboot: Power down" not in serial:
        raise ValueError("guest assertions, cleanup, or clean shutdown not verified")
    matches = DATA.fullmatch(lines[0])
    if not matches:
        raise ValueError("missing guest counters")
    active = matches[1].decode("ascii")
    if active != expected:
        raise ValueError(f"expected compressor {expected}, guest selected {active}")
    original, payload, allocated, same = map(int, matches.groups()[1:])
    if original != 32 * 4096 or not 0 < payload <= original or allocated <= 0 or not 0 < same <= 32:
        raise ValueError("invalid guest counters")
    return dict(compressor=active, original_bytes=original, payload_bytes=payload,
                zsmalloc_bytes=allocated, same_pages=same)


def run(args, guest):
    inputs = locked_inputs(args.input_dir, args.pins)
    args.output_dir.mkdir()
    with tempfile.TemporaryDirectory(prefix="charon-mem-verify-") as name:
        tmp = Path(name)
        image, cpio, init = tmp / "Image", tmp / "initramfs.cpio", tmp / "init"
        subprocess.run(
            ["aarch64-linux-gnu-gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
             "-static", "-pthread", str(guest), "-o", str(init)],
            check=True, timeout=60, stdin=subprocess.DEVNULL,
        )
        init_data = init.read_bytes()
        with cpio.open("wb") as output:
            make_initramfs(output, init_data, inputs)
        image.write_bytes(inputs["Image"])
        serial_path = args.output_dir / "guest.serial"
        with serial_path.open("xb") as log:
            subprocess.run(qemu_command(image, cpio, args.qemu_firmware_dir),
                           stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                           check=True, timeout=120)
        serial = read_regular(serial_path, 16 << 20)
        report = {
            "scope": "QEMU scratch block I/O; not real swap or device acceptance",
            "input_sha256": {name: sha256(data) for name, data in sorted(inputs.items())},
            "init_sha256": sha256(init_data),
            "serial_sha256": sha256(serial),
            "checks": ["mixed-page-round-trip", "disjoint-slot-concurrency",
                       "discard", "reset", "hot-remove"],
            "stats": verify_serial(serial, args.expect_compressor),
        }
        (args.output_dir / "result.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=Path, help="contains Image and optional matching modules")
    parser.add_argument("output_dir", type=Path, help="must not exist")
    parser.add_argument("--pins", required=True, type=Path, help="reviewed artifact file SHA256 map")
    parser.add_argument("--expect-compressor", required=True, help="expected boot-selected algorithm")
    parser.add_argument("--qemu-firmware-dir", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", args.expect_compressor):
        parser.error("invalid compressor token")
    try:
        run(args, Path(__file__).resolve().parents[1] / "tests/charon-mem-verify-guest.c")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Memory guest verification failed: {error}\n")


if __name__ == "__main__":
    main()
