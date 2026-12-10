#!/usr/bin/env python3
"""Collect same-build Android stock-module evidence locally. Never loads a module."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

PARTITIONS = ("vendor_boot", "vendor_dlkm", "system_dlkm")
LOAD_FILE = re.compile(r"(?:modules\.load(?:\.[a-zA-Z0-9_-]+)?|modules\.(?:dep|softdep|blocklist|options))\Z")
MODVER = re.compile(r"(0x[0-9A-Fa-f]{8})\s+([A-Za-z_][A-Za-z0-9_]*)\Z")
ELF64_LE_ARM64 = b"\x02\x01"
MARKER = b"~Module signature appended~\n"
KEYS = ("name", "depends", "softdep", "vermagic", "signer", "sig_key", "sig_hashalgo")
MAX_MODULE = 64 * 1024 * 1024

def command(*args):
    p = subprocess.run(args, check=True, timeout=20, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.stdout.decode("utf-8", "strict")

def file_bytes(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"not a regular non-symlink file: {path.name}")
    with path.open("rb") as f:
        data = f.read(limit+1)
    if not data or len(data) > limit:
        raise ValueError(f"empty or oversized file: {path.name}")
    return data

def sha(data):
    return hashlib.sha256(data).hexdigest()

def signature_status(data):
    if not data.endswith(MARKER):
        return "missing"
    tail = data[-len(MARKER)-12:-len(MARKER)]
    if len(tail) != 12:
        return "malformed"
    size = int.from_bytes(tail[8:], "big")
    if tail[2] != 2 or any(tail[:2] + tail[3:8]) or not (0 < size < len(data)-len(MARKER)-12):
        return "malformed"
    return "pkcs7_trailer_present_not_verified"

def inspect_module(path, invoke=command):
    data=file_bytes(path, MAX_MODULE)
    if len(data)<64 or data[:4]!=b"\x7fELF" or data[4:6]!=ELF64_LE_ARM64 or data[16:20]!=b"\x01\x00\xb7\x00":
        raise ValueError(f"not a little-endian AArch64 relocatable ELF: {path.name}")
    info = {}
    for line in invoke("modinfo", str(path)).splitlines():
        key, sep, val = line.partition(":")
        if sep and key.strip() in KEYS:
            info.setdefault(key.strip(), []).append(val.strip())
    if len(info.get("name", []))!=1 or len(info.get("vermagic", []))!=1 or not info["name"][0] or not info["vermagic"][0]:
        raise ValueError(f"missing unique module name or vermagic: {path.name}")
    imports={}
    for row in invoke("modprobe", "--show-modversions", str(path)).splitlines():
        if not row.strip():
            continue
        m=MODVER.fullmatch(row.strip())
        if not m or m[2] in imports:
            raise ValueError(f"invalid or duplicate modversion record: {path.name}")
        imports[m[2]]=m[1].lower()
    return {"bytes":len(data), "sha256":sha(data), "info":info, "modversions":imports,
            "signature_status":signature_status(data)}

def collect(root, build, fingerprint, invoke=command):
    if not re.fullmatch(r"PJZ110_17\.[A-Za-z0-9.]+\(CN01\)", build):
        raise ValueError("expected an exact PJZ110 ColorOS 17 CN01 build")
    if not fingerprint or "/" not in fingerprint or ":" not in fingerprint or any(c.isspace() for c in fingerprint):
        raise ValueError("expected a full stock Android build fingerprint")
    partitions={}
    for partition in PARTITIONS:
        p=root/partition
        if p.is_symlink() or not p.is_dir():
            raise ValueError(f"missing extracted partition root: {partition}")
        modules, index={}, {}
        def onerror(exc):
            raise exc
        for dirname, subdirs, filenames in os.walk(p, followlinks=False, onerror=onerror):
            subdirs.sort()
            for name in sorted(filenames):
                child=Path(dirname)/name
                key=child.relative_to(p).as_posix()
                if re.search(r"\.ko\.(?:xz|gz|zst)\Z",name):
                    raise ValueError(f"compressed module requires explicit, hash-preserving intake support: {key}")
                if name.endswith(".ko"):
                    modules[key]=inspect_module(child, invoke)
                elif LOAD_FILE.fullmatch(name):
                    d=file_bytes(child, 4*1024*1024)
                    index[key]={"sha256":sha(d),"text":d.decode("utf-8","strict")}
        if not modules:
            raise ValueError(f"no modules captured for required partition: {partition}")
        partitions[partition]={"modules":modules,"load_indexes":index}
    return {"schema_version":1,"caller_asserted_build":build,"caller_asserted_fingerprint":fingerprint,
            "ota_authenticity_verified":False,"target_abi_verified":False,"flashable":False,"partitions":partitions}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--build",required=True)
    p.add_argument("--fingerprint",required=True)
    a=p.parse_args()
    try:
        if a.root.is_symlink() or not a.root.is_dir():
            raise ValueError("use a local extracted stock root")
        result=collect(a.root.resolve(),a.build,a.fingerprint)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        p.exit(2,f"stock evidence rejected: {e}\n")
    print(json.dumps(result,sort_keys=True,indent=2))

if __name__ == "__main__":
    main()
