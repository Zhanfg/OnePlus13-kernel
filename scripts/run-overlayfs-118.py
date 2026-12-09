#!/usr/bin/env python3
"""Check basic OverlayFS semantics on exact stock/candidate 4K Debug Images."""
import argparse
import hashlib
import pathlib
import stat
import subprocess
import tempfile

PINS = {
    "stock": "e0275542367a80164b19233b030346144c5a1e8c93d9af5905fc5e105aa8d32d",
    "acl": "c47e8d5dd10660ad44de5da1b5278f0511d7ce309493c2fc67d40213209066cb",
}
EXPECTED = (
    b"CHARON_OVERLAY_COPY_UP",
    b"CHARON_OVERLAY_DELETE_PERSISTED",
    b"CHARON_OVERLAY_READ_ONLY_AND_CLEAN",
)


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
    with tempfile.TemporaryDirectory(prefix="charon-overlay-118-") as temp:
        tmp = pathlib.Path(temp)
        guest = pathlib.Path(__file__).resolve().parents[1] / "tests/overlayfs-smoke-118.c"
        image, cpio = tmp / "Image", tmp / "init.cpio"
        cmd = ["qemu-system-aarch64"]
        if args.qemu_firmware_dir:
            cmd += ["-L", str(args.qemu_firmware_dir)]
        cmd += ["-machine", "virt,accel=tcg", "-cpu", "cortex-a57", "-m", "768M",
                "-smp", "2", "-nodefaults", "-nic", "none", "-display", "none",
                "-monitor", "none", "-serial", "stdio", "-no-reboot",
                "-kernel", str(image), "-initrd", str(cpio),
                "-append", "console=ttyAMA0 rdinit=/init"]
        gcc = ["aarch64-linux-gnu-gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-static"]
        subprocess.run(gcc + [str(guest), "-o", str(tmp / "init")], check=True, timeout=60)
        with cpio.open("wb") as out:
            for n in ("dev", "scratch", "lower", "merged"):
                newc_entry(out, n, stat.S_IFDIR | 0o755)
            newc_entry(out, "dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
            newc_entry(out, "init", stat.S_IFREG | 0o755, (tmp / "init").read_bytes())
            newc_entry(out, "TRAILER!!!", 0)
        for arm, data in images.items():
            image.write_bytes(data)
            log = args.output_dir / f"{arm}.serial"
            with log.open("wb") as out:
                subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, check=True, timeout=60)
            data = log.read_bytes()
            lines = tuple(line for line in data.splitlines() if line.startswith(b"CHARON_OVERLAY_"))
            if lines != EXPECTED or b"reboot: Power down" not in data:
                raise ValueError(f"Unexpected OverlayFS behavior or unclean shutdown: {log}")
            fallback = all(item in data for item in (
                b"overlayfs: failed to set xattr on upper",
                b"falling back to redirect_dir=nofollow",
                b"falling back to uuid=null",
            ))
            if fallback != (arm == "stock") or (
                arm == "acl" and b"overlayfs: failed to set xattr on upper" in data
            ):
                raise ValueError(f"Unexpected upper-layer xattr behavior: {log}")
            print(f"{arm}: passed; serial_sha256={hashlib.sha256(data).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=pathlib.Path)
    parser.add_argument("output_dir", type=pathlib.Path)
    parser.add_argument("--qemu-firmware-dir", type=pathlib.Path)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"OverlayFS guest validation failed: {exc}\n")


if __name__ == "__main__":
    main()
