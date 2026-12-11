#!/usr/bin/env python3
"""Verify immutable OEM source overlay or check the resulting Image config."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import urlopen

mode, lock_path, arg = sys.argv[1:]
lock = json.loads(Path(lock_path).read_text())
src = lock["source"]

def require(ok, message):
    if not ok:
        raise SystemExit(message)

def git(directory, *args):
    return subprocess.check_output(["git", "-C", str(directory), *args], text=True).strip()

def blob(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()

if mode == "stage":
    root = Path(arg).resolve()
    require(git(root, "rev-parse", "HEAD") == lock["stock"], "wrong OEM common")
    require(re.fullmatch(r"[0-9a-f]{40}", src["sha"]), "invalid commit pin")
    requested = {}
    stock = (root / "arch/arm64/configs/gki_defconfig").read_bytes()
    for name, item in lock["overlay"].items():
        dest = root / name
        require(dest.is_relative_to(root) and ".." not in Path(name).parts and not dest.is_symlink(),
                "overlay must not use symlinks or escape its source")
        if item["before"]:
            require(dest.is_file() and blob(dest.read_bytes()) == item["before"], f"stock drift: {name}")
        else:
            require(not dest.exists(), f"stock file unexpectedly present: {name}")
        with urlopen(f"https://raw.githubusercontent.com/Zhanfg/Charon/{src['sha']}/{name}", timeout=30) as reply:
            raw = reply.read(1024 * 1024 + 1)
        require(len(raw) <= 1024 * 1024 and blob(raw) == item["after"], f"candidate blob drift: {name}")
        requested[name] = raw
    cfg = requested["arch/arm64/configs/gki_defconfig"]
    expected = {l.encode() for l in lock["added_defconfig"]}
    actual = [l for l in cfg.splitlines() if l in expected]
    require(len(actual) == len(expected) and set(actual) == expected, "feature config lost or duplicated")
    require(b"".join(l for l in cfg.splitlines(keepends=True) if l.rstrip(b"\r\n") not in expected) == stock,
            "non-allowlisted OEM config changed")
    for name, raw in requested.items():
        (root / name).write_bytes(raw)
    git(root, "add", "--", *requested)
    require(git(root, "write-tree") == src["tree"], "resolved Charon source tree mismatch")
    print(src["sha"])
elif mode == "config":
    rows = set(Path(arg).read_text().splitlines())
    chosen = next((l for l in rows if l.startswith("CONFIG_CC_VERSION_TEXT=")), "")
    require(all(v in chosen for v in (lock["compiler"]["revision"], lock["compiler"]["llvm_project"], "clang version 18.0.0")),
            "kernel compiler fingerprint differs")
    defaults = {
        "CONFIG_ARM64_4K_PAGES=y", "CONFIG_CLANG_VERSION=180000",
        'CONFIG_ZRAM_DEF_COMP="lz4"', 'CONFIG_DEFAULT_TCP_CONG="cubic"',
        "CONFIG_SECURITY_SELINUX=y", "CONFIG_MODVERSIONS=y",
        "CONFIG_MODULE_SIG=y", "CONFIG_MODULE_SIG_PROTECT=y", "CONFIG_MODULE_SIG_ALL=y",
        "CONFIG_TRIM_UNUSED_KSYMS=y", "CONFIG_SLIM_SCHED=y", "CONFIG_SCHED_CLASS_EXT=y", "CONFIG_TMPFS_XATTR=y",
        "# CONFIG_MODULE_SIG_FORCE is not set",
    }
    missing = sorted((set(lock["added_defconfig"]) | defaults) - rows)
    require(not missing, "lost required Image configuration: " + ", ".join(missing))
    print(chosen)
elif mode == "symvers":
    want = lock["required_stock_export"]
    rows = [line.split() for line in Path(arg).read_text().splitlines()]
    hits = [row for row in rows if len(row) >= 2 and row[1] == want["symbol"]]
    expected = [want[k] for k in ("crc", "symbol", "provider", "kind")]
    require(hits == [expected], f"generated OEM stock-export mismatch: {hits!r}; expected {expected!r}")
    print("checked generated stock export:", *hits[0])
else:
    raise SystemExit("expected stage, config or symvers")
