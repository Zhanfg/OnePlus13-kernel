#!/usr/bin/env python3
"""Apply only the reviewed ICE hunk in the disposable audit tree, fail closed."""
import pathlib
import subprocess
import sys

PATH = "drivers/net/ethernet/intel/ice/ice_txrx.c"
STAGES = [
    "eae4376c6859525c29f7a1004ded7099bc56ea8c",
    "4e110a008a257c9962b5fe127709c7552f4def38",
    "0139c393980aa55459c9d2c010896173082e2600",
]
EXPECTED = STAGES[2]
HUNK = b"\t/* record the location of the first descriptor for this packet */\n\tfirst = &tx_ring->tx_buf[tx_ring->next_to_use];\n\n\tif (unlikely(ipv6_hopopt_jumbo_remove(skb)))\n\t\tgoto out_drop;\n"

def git(*args):
    return subprocess.check_output(["git", *args])

def resolve():
    if git("diff", "--name-only", "--diff-filter=U").decode().splitlines() != [PATH]:
        raise SystemExit("Unexpected conflict set")
    for stage, expected in enumerate(STAGES, 1):
        if git("rev-parse", f":{stage}:{PATH}").decode().strip() != expected:
            raise SystemExit("Unexpected conflict stage")
    p = pathlib.Path(PATH)
    data = p.read_bytes()
    lines = data.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.startswith(b"<<<<<<< ")]
    ends = [i for i, line in enumerate(lines) if line.startswith(b">>>>>>> ")]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise SystemExit("Unexpected conflict markers")
    resolved = b"".join(lines[:starts[0]]) + HUNK + b"".join(lines[ends[0]+1:])
    import hashlib
    sha = hashlib.sha1(b"blob " + str(len(resolved)).encode() + b"\0" + resolved).hexdigest()
    if sha != EXPECTED:
        raise SystemExit("Unexpected resolved blob")
    p.write_bytes(resolved)
    git("add", "--", PATH)
    print("Reviewed ICE hunk staged only in audit tree:", sha)

if __name__ == "__main__":
    resolve()
