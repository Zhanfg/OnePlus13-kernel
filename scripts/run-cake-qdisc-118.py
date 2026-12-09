#!/usr/bin/env python3
"""Replay CAKE, PIE, or built-in FQ/FQ-CoDel on exact 4K Debug Images."""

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
PIE_PINS = {
    "Image": (64 << 20, "16beb51d5aa8545013c4b13497791a4333e42c12780fb8c6ff5bede3d4aa4958"),
    "sch_pie.ko": (4 << 20, "501ffd2faaf069615491b1d924338dfba4435f6492183808da80cf261ac21baf"),
}
BUILTIN_PINS = {
    "stock-Image": (64 << 20, "e0275542367a80164b19233b030346144c5a1e8c93d9af5905fc5e105aa8d32d"),
    "lz4-Image": (64 << 20, "4207de09ba5bb8281951e3edb9e8458880fab8a6eef89e86b575bf1a6f862cf8"),
}
BUILTIN_MARKERS = (
    b"CHARON_QDISC_PASS fq packets=16 bytes=1536 restored=1",
    b"CHARON_QDISC_PASS fq_codel packets=16 bytes=1536 restored=1",
)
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
    if args.builtins:
        pins, arms, markers = BUILTIN_PINS, ("stock", "lz4"), BUILTIN_MARKERS
        module, define = None, "-DBUILTIN_QDISCS"
    elif args.pie:
        pins, arms = PIE_PINS, ("pie",)
        markers = tuple(line.replace(b"CHARON_CAKE_", b"CHARON_PIE_") for line in MARKERS)
        module, define = "sch_pie.ko", "-DPIE_QDISC"
    else:
        pins, arms, markers = PINS, ("cake",), MARKERS
        module, define = "sch_cake.ko", None
    for name, (limit, digest) in pins.items():
        p = args.input_dir / name
        if p.is_symlink() or not p.is_file():
            raise ValueError(f"Expected regular guest input: {p}")
        with p.open("rb") as source:
            data = source.read(limit + 1)
        if len(data) > limit or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Guest input digest rejected: {p}")
        inputs[name] = data
    args.output_dir.mkdir()
    with tempfile.TemporaryDirectory(prefix="charon-qdisc-118-") as temp:
        tmp = pathlib.Path(temp)
        guest = pathlib.Path(__file__).resolve().parents[1] / "tests/cake-qdisc-smoke-118.c"
        gcc = ["aarch64-linux-gnu-gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-static"]
        if define:
            gcc.append(define)
        subprocess.run(gcc + [str(guest), "-o", str(tmp / "init")], check=True, timeout=60)
        image = tmp / "Image"
        cpio = tmp / "init.cpio"
        with cpio.open("wb") as out:
            newc_entry(out, "dev", stat.S_IFDIR | 0o755)
            newc_entry(out, "dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
            newc_entry(out, "init", stat.S_IFREG | 0o755, (tmp / "init").read_bytes())
            if module:
                newc_entry(out, module, stat.S_IFREG | 0o400, inputs[module])
            newc_entry(out, "TRAILER!!!", 0)
        cmd = ["qemu-system-aarch64"]
        if args.qemu_firmware_dir:
            cmd += ["-L", str(args.qemu_firmware_dir)]
        cmd += ["-machine", "virt,accel=tcg", "-cpu", "cortex-a57", "-m", "768M",
                "-smp", "2", "-nodefaults", "-nic", "none", "-display", "none",
                "-monitor", "none", "-serial", "stdio", "-no-reboot",
                "-kernel", str(image), "-initrd", str(cpio), "-append",
                "console=ttyAMA0 rdinit=/init"]
        for arm in arms:
            image.write_bytes(inputs[arm + "-Image" if args.builtins else "Image"])
            log = args.output_dir / f"{arm}.serial"
            with log.open("wb") as out:
                subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, check=True, timeout=60)
            data = log.read_bytes()
            lines = [line for line in data.splitlines()
                     if line.startswith((b"CHARON_CAKE_", b"CHARON_PIE_", b"CHARON_QDISC_"))]
            if tuple(lines) != markers or b"reboot: Power down" not in data:
                raise ValueError(f"Missing checks or clean shutdown: {log}")
            print(f"{arm} passed; serial_sha256={hashlib.sha256(data).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=pathlib.Path)
    parser.add_argument("output_dir", type=pathlib.Path)
    parser.add_argument("--qemu-firmware-dir", type=pathlib.Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--builtins", action="store_true", help="replay FQ and FQ-CoDel without modules")
    mode.add_argument("--pie", action="store_true", help="replay the signed PIE module")
    try:
        run(parser.parse_args())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Qdisc guest validation failed: {exc}\n")


if __name__ == "__main__":
    main()
