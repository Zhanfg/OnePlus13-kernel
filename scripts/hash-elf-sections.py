#!/usr/bin/env python3
"""Emit only size/digest evidence for kernel ELF sections, never section bytes."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


SECTIONS = (".text", ".rodata", ".notes", ".init.text", ".init.rodata", ".data",
            ".BTF", ".note.gnu.build-id")
ROW = re.compile(
    r"^\s*\[\s*\d+\]\s+(\S+)\s+(\S+)\s+[\da-fA-F]+"
    r"\s+([\da-fA-F]+)\s+([\da-fA-F]+)\s"
)


def summarize(path, headers, layout=None):
    report = dict.fromkeys(SECTIONS)
    with path.open("rb") as source:
        length = os.fstat(source.fileno()).st_size
        for line in headers.splitlines():
            match = ROW.match(line)
            if not match or match[1] not in report:
                continue
            name, kind, offset_text, size_text = match.groups()
            if report[name] is not None or kind == "NOBITS":
                raise ValueError(f"unexpected duplicate or non-file section: {name}")
            offset, size = int(offset_text, 16), int(size_text, 16)
            if offset + size > length:
                raise ValueError(f"section outside ELF: {name}")
            if name == ".BTF" and layout is not None:
                from btf_layout import MAX_BTF, summarize_btf
                if not 24 <= size <= MAX_BTF:
                    raise ValueError("missing or oversized .BTF layout evidence")
                source.seek(offset)
                data = source.read(size)
                if len(data) != size:
                    raise ValueError("truncated .BTF layout evidence")
                layout.update(summarize_btf(data))
            source.seek(offset)
            digest = hashlib.sha256()
            remaining = size
            while remaining:
                data = source.read(min(remaining, 1024 * 1024))
                if not data:
                    raise ValueError(f"section is truncated: {name}")
                digest.update(data)
                remaining -= len(data)
            report[name] = {"bytes": size, "sha256": digest.hexdigest()}
    if any(not (report[name] or {}).get("bytes") for name in (".text", ".rodata")):
        raise ValueError("missing nonempty ELF .text or .rodata")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    parser.add_argument("--layout-output", type=Path,
                        help="also write bounded BTF layout digests for selected structs")
    args = parser.parse_args()
    layout = {} if args.layout_output else None
    try:
        if not args.elf.is_file():
            raise ValueError("expected a regular ELF file")
        headers = subprocess.check_output(
            ["readelf", "--sections", "--wide", "--", str(args.elf)],
            text=True, env={**os.environ, "LC_ALL": "C"}, timeout=30
        )
        report = summarize(args.elf, headers, layout)
        if args.layout_output:
            if not layout:
                raise ValueError("missing .BTF layout evidence")
            args.layout_output.write_text(json.dumps({
                "schema_version": 1,
                "scope": "BTF struct size and member-layout digests only; not KMI acceptance",
                "structs": layout,
            }, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"ELF section evidence failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"schema_version": 1, "sections": report}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
