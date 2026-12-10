#!/usr/bin/env python3
"""Require the actual base-pool and record KUnit cases in the guest UART."""
import re
import sys
from pathlib import Path

log = Path(sys.argv[1]).read_text(errors="replace")
required = ("pool_ranked", "pool_lifetime", "pool_limits",
            "record_lifetime", "record_budget", "charon-sddc-pool", "charon-sddc-record")
if re.search(r"\bnot ok \d+\b.*(?:charon-sddc|pool_|record_)", log):
    raise SystemExit("failure in the Charon KUnit names")
for name in required:
    rows = re.findall(rf"\bok \d+ -? ?{re.escape(name)}\s*(?:#.*)?$", log, re.M)
    if len(rows) != 1 or any("SKIP" in row.upper() for row in rows):
        raise SystemExit("required executed KUnit result absent, duplicate, or skipped: " + name)
print("verified 5 KUnit cases and both suite conclusions")
