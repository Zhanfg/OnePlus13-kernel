#!/usr/bin/env python3
"""Apply the one accepted configuration experiment without changing OEM module form."""
from pathlib import Path
import sys

def configure(path, profile):
    p = Path(path)
    text = p.read_text()
    if profile == "stock":
        return
    if profile != "memory-lz4":
        raise ValueError("unknown profile: " + profile)
    anchor = "CONFIG_ZRAM=m\n"
    if text.count(anchor) != 1 or any(line.startswith("CONFIG_ZRAM_DEF_COMP_") for line in text.splitlines()):
        raise ValueError("unexpected source zram configuration")
    p.write_text(text.replace(anchor, anchor+"CONFIG_ZRAM_DEF_COMP_LZ4=y\n", 1))

if __name__ == "__main__":
    configure(*sys.argv[1:])
