#!/usr/bin/env python3
"""Retain same-run GKI module bytes/indexes; no partition output and no module loading."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import stat
import subprocess
import tempfile

M = runpy.run_path(str(Path(__file__).with_name("collect-preview01-system-dlkm.py")))
MAX_INDEX = 8 * 1024 * 1024
MAX_COHORT = 128 * 1024 * 1024
MAX_COUNT = 1024
BOOT_ROOTS = {"bluetooth.ko", "rtl8150.ko", "9pnet_fd.ko"}


def collect(image, out, debugfs="debugfs"):
    if image.is_symlink() or not image.is_file():
        raise ValueError("exact OEM flattened system_dlkm image unavailable")
    with image.open("rb") as f:
        f.seek(1080)
        if f.read(2) != b"\x53\xef":
            raise ValueError("expected exact flattened ext4 image")
    image = image.resolve()
    out.mkdir(exist_ok=False)
    (out / "modules").mkdir()
    (out / "indexes").mkdir()
    modules, indexes, used, total = {}, {}, set(), 0
    with tempfile.TemporaryDirectory(prefix="charon-cohort-") as d:
        temp = Path(d)
        files = M["locate_modules"](debugfs, image, temp, None)
        if not 0 < len(files) <= MAX_COUNT:
            raise ValueError("empty or excessive GKI cohort")
        for name, found in sorted(files.items()):
            if len(found) != 1:
                raise ValueError("ambiguous exact ext4 basename: " + name)
            path, inode, mode, size = found[0]
            if name.endswith((".ko.gz", ".ko.xz", ".ko.zst")):
                raise ValueError("compressed module format must be independently audited: " + name)
            is_ko = name.endswith(".ko")
            if inode in used or not stat.S_ISREG(mode):
                raise ValueError("non-regular or duplicate ext4 inode: " + name)
            if not 0 <= size <= (M["MAX_MODULE"] if is_ko else MAX_INDEX) or is_ko and size == 0:
                raise ValueError("invalid cohort member size: " + name)
            used.add(inode)
            total += size
            if total > MAX_COHORT:
                raise ValueError("cohort exceeds byte budget")
            token = f"module-{inode}"
            dumped = temp / token
            output = M["run_debugfs"](debugfs, image, f"dump <{inode}> {token}", temp)
            if output.strip() or dumped.is_symlink() or not dumped.is_file() or dumped.stat().st_size != size:
                raise ValueError("regular inode dump did not match the listed bytes: " + name)
            data = dumped.read_bytes()
            if is_ko:
                if not (data[:6] == b"\x7fELF\x02\x01" and data[16:20] == b"\x01\x00\xb7\x00"
                        and M["audit"].module_trailer(data)):
                    raise ValueError("wrong module type or absent structural signature: " + name)
            else:
                if b"\0" in data:
                    raise ValueError("NUL in a required depmod text index: " + name)
                data.decode("utf-8", "strict")
            dst = out / ("modules" if is_ko else "indexes") / name
            dst.write_bytes(data)
            dumped.unlink()
            (modules if is_ko else indexes)[name] = {
                "source_path": path.as_posix(), "bytes": size, "sha256": hashlib.sha256(data).hexdigest()}
    if not modules:
        raise ValueError("no signed module members found in exact cohort")
    absent_indexes = sorted(x for x in ("modules.dep", "modules.load") if not indexes.get(x, {}).get("bytes"))
    return {"scope": "offline module/index bytes only from one exact flatten ext4 image",
            "source_image_name": image.name, "source_image_sha256": M["sha"](image),
            "total_bytes": total, "modules": modules, "indexes": indexes,
            "missing_stock_direct_roots_under_review": sorted(BOOT_ROOTS - modules.keys()),
            "missing_or_empty_core_indexes": absent_indexes,
            "cryptographic_signature_verified": False, "device_trust_verified": False,
            "flashable": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dist", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("report", type=Path)
    a = p.parse_args()
    try:
        result = collect(a.dist / M["IMAGE"], a.out)
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        a.report.write_text(json.dumps({"flashable": False, "error": str(e)}, indent=2) + "\n")
        p.exit(1, f"Unable to capture exact same-run GKI cohort: {e}\n")
    encoded = json.dumps(result, indent=2, sort_keys=True) + "\n"
    a.report.write_text(encoded)
    (a.out / "inventory.json").write_text(encoded)
    (a.out / "DO_NOT_FLASH.txt").write_text("Offline raw module inspection only. Not a partition image or installer.\n")


if __name__ == "__main__":
    main()
