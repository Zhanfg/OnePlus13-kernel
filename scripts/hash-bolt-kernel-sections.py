#!/usr/bin/env python3
"""Hash selected ARM64 vmlinux sections or compare the sign-key controls."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

SECTIONS = {".text", ".init.text", ".rodata", ".data", ".BTF", "__ksymtab", "__ksymtab_gpl"}
REQUIRED = {".text", ".init.text", ".rodata", ".data", ".BTF"}


def digest_sections(p):
    with p.open("rb") as f:
        size = p.stat().st_size

        def read(off, count):
            if off > size or count > size - off:
                raise ValueError("section outside ELF")
            f.seek(off)
            data = f.read(count)
            if len(data) != count:
                raise ValueError("short ELF read")
            return data

        raw = read(0, 64)
        if raw[:7] != b"\x7fELF\x02\x01\x01" or struct.unpack_from("<H", raw, 18)[0] != 183:
            raise ValueError("expected little-endian ARM64 ELF64")
        table_off = struct.unpack_from("<Q", raw, 40)[0]
        width, count, strings_index = struct.unpack_from("<HHH", raw, 58)
        if width != 64 or not 0 < strings_index < count <= 8192:
            raise ValueError("invalid ELF section table")
        table = read(table_off, width * count)

        def section(n):
            return struct.unpack_from("<IIQQQQ", table, width * n)

        _name, kind, _flags, _addr, off, length = section(strings_index)
        if kind != 3 or not 0 < length <= 1048576:
            raise ValueError("invalid section name table")
        strings = read(off, length)
        results = {}
        for n in range(1, count):
            pos, kind, _flags, address, off, length = section(n)
            end = strings.find(b"\0", pos)
            if end < 0:
                raise ValueError("invalid section name")
            name = strings[pos:end].decode("ascii")
            if name not in SECTIONS:
                continue
            if name in results or kind == 8 or length == 0 or off > size or length > size - off:
                raise ValueError("duplicate or invalid target section " + name)
            sha = hashlib.sha256()
            left = length
            f.seek(off)
            while left:
                chunk = f.read(min(left, 1048576))
                if not chunk:
                    raise ValueError("truncated section " + name)
                sha.update(chunk)
                left -= len(chunk)
            results[name] = {"size": length, "address": address, "sha256": sha.hexdigest()}
        if not REQUIRED <= results.keys():
            raise ValueError("required sections absent: " + str(sorted(REQUIRED - results.keys())))
        return results


def compare(directory):
    groups = ("fresh-key-1", "fixed-key", "fresh-key-2")
    sections = {n: json.loads((directory / f"{n}-sections.json").read_text()) for n in groups}
    certs = {n: (directory / f"{n}-public-cert.sha256").read_text().strip() for n in groups}
    images = {n: (directory / f"{n}-image.sha256").read_text().split()[0] for n in groups}
    a, fixed, fresh = groups
    if not certs[a] == certs[fixed] or certs[a] == certs[fresh]:
        raise ValueError("signing certificate controls did not hold")
    return {"images": images, "public_certificate_sha256": certs,
            "same_key_image_identical": images[a] == images[fixed],
            "fresh_key_image_identical": images[a] == images[fresh],
            "section_comparisons": {
                mode: {name: sections[a].get(name) == sections[trial].get(name)
                       for name in sorted(sections[a].keys() | sections[trial].keys())}
                for mode, trial in (("same_key", fixed), ("fresh_key", fresh))
            }}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--compare", action="store_true")
    args = p.parse_args()
    result = compare(args.path) if args.compare else digest_sections(args.path)
    print(json.dumps(result, indent=2, sort_keys=True))
