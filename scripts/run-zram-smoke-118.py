#!/usr/bin/env python3
"""Boot only the digest-pinned Charon Debug pairs in an isolated guest."""

import argparse
import hashlib
import os
import pathlib
import stat
import subprocess
import tempfile


PINS = {
    "stock": {
        "Image": "e0275542367a80164b19233b030346144c5a1e8c93d9af5905fc5e105aa8d32d",
        "zsmalloc.ko": "8adc222707db76ee199e0e32fcb2a593d223fd69e4572f1d8ae45cf86f712eba",
        "zram.ko": "34cd8e9af9d652f7b398276491dcda52402c81d444a57f89bc8474a7745b65ef",
    },
    "lz4": {
        "Image": "4207de09ba5bb8281951e3edb9e8458880fab8a6eef89e86b575bf1a6f862cf8",
        "zsmalloc.ko": "077ce4808b0c550d6df716c9817229b6ff7ce9ede059c4cf6c672fa45c988ce9",
        "zram.ko": "910b1e24ddc991fafa09829fb84a2f49202f9de39feeb81f0c048a857af061b7",
    },
}
ALGORITHM = {"stock": "lzo-rle", "lz4": "lz4"}


def newc_entry(out, name, mode, data=b"", major=0, minor=0):
    name = name.encode("ascii") + b"\x00"
    fields = [0, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(name), 0]
    header = b"070701" + b"".join(f"{v:08x}".encode("ascii") for v in fields) + name
    out.write(header + b"\x00" * (-len(header) % 4))
    out.write(data + b"\x00" * (-len(data) % 4))


def read_inputs(input_dir):
    validated = {}
    for variant, pins in PINS.items():
        for name, expected in pins.items():
            path = input_dir / f"{variant}-{name}"
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Expected a regular input: {path}")
            maximum = 64 << 20 if name == "Image" else 4 << 20
            with path.open("rb") as stream:
                data = stream.read(maximum + 1)
            if len(data) > maximum or hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"Input digest or length rejected: {path}")
            validated[variant, name] = data
    return validated


def replay(input_dir, output_dir, guest_source, firmware_dir, writeback=False, recompress=False):
    validated = read_inputs(input_dir)
    output_dir.mkdir()
    with tempfile.TemporaryDirectory(prefix="charon-zram-118-") as tmp:
        tmp = pathlib.Path(tmp)
        init = tmp / "init"
        subprocess.run(
            ["aarch64-linux-gnu-gcc", "-O2", "-Wall", "-Wextra", "-Werror",
             "-static", str(guest_source), "-o", str(init)],
            check=True, timeout=60,
        )
        init_data = init.read_bytes()
        for variant, algorithm in ALGORITHM.items():
            image, cpio = tmp / "Image", tmp / "initramfs.cpio"
            image.write_bytes(validated[variant, "Image"])
            with cpio.open("wb") as out:
                for directory in ("dev", "sys"):
                    newc_entry(out, directory, stat.S_IFDIR | 0o755)
                newc_entry(out, "dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
                newc_entry(out, "init", stat.S_IFREG | 0o755, init_data)
                for mod in ("zsmalloc.ko", "zram.ko"):
                    newc_entry(out, mod, stat.S_IFREG | 0o644, validated[variant, mod])
                newc_entry(out, "TRAILER!!!", 0)
            guest_args = algorithm
            if writeback:
                guest_args += " writeback"
            if recompress:
                guest_args += " recompress"
            cmd = ["qemu-system-aarch64"]
            if firmware_dir:
                cmd += ["-L", str(firmware_dir)]
            cmd += ["-machine", "virt,accel=tcg", "-cpu", "cortex-a57", "-m", "768M",
                    "-smp", "2", "-nodefaults", "-nic", "none", "-display", "none",
                    "-monitor", "none", "-serial", "stdio", "-no-reboot",
                    "-kernel", str(image), "-initrd", str(cpio), "-append",
                    f"console=ttyAMA0 rdinit=/init -- {guest_args}"]
            log_path = output_dir / f"{variant}.serial"
            with log_path.open("wb") as log:
                subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True,
                               timeout=60, env={**os.environ, "LC_ALL": "C"})
            log_data = log_path.read_bytes()
            marker = f"CHARON_ZRAM_PASS {algorithm} pages=16 page_size=4096".encode()
            lines = log_data.splitlines()
            writeback_marker = b"CHARON_ZRAM_WRITEBACK_PASS budget=1 writes=1 reads=1"
            recompress_marker = b"CHARON_ZRAM_RECOMPRESS_PASS algorithm=zstd pages=16"
            if (lines.count(marker) != 1 or lines.count(writeback_marker) != int(writeback)
                    or lines.count(recompress_marker) != int(recompress)
                    or b"CHARON_ZRAM_FAIL" in log_data
                    or b"reboot: Power down" not in log_data):
                raise ValueError(f"Guest assertion or shutdown not verified; see {log_path}")
            if writeback:
                print(f"{variant}: {writeback_marker.decode()}")
            if recompress:
                print(f"{variant}: {recompress_marker.decode()}")
            print(f"{variant}: {marker.decode()} serial_sha256={hashlib.sha256(log_data).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=pathlib.Path)
    parser.add_argument("output_dir", type=pathlib.Path)
    parser.add_argument("--qemu-firmware-dir", type=pathlib.Path)
    parser.add_argument("--writeback", action="store_true",
                        help="also validate the writeback budget using volatile guest RAM")
    parser.add_argument("--recompress", action="store_true",
                        help="also validate idle-page ZSTD recompression inside the guest")
    args = parser.parse_args()
    try:
        replay(args.input_dir, args.output_dir,
               pathlib.Path(__file__).resolve().parents[1] / "tests" / "zram-smoke-118.c",
               args.qemu_firmware_dir, args.writeback, args.recompress)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"ZRAM guest validation failed: {exc}\n")


if __name__ == "__main__":
    main()
