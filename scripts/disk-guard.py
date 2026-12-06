#!/usr/bin/env python3
"""Run one CI phase while preserving space for runner logs and evidence."""
import argparse
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reserve-gib", type=float, default=6)
    parser.add_argument("--interval", type=float, default=3)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    a = parser.parse_args()
    if a.reserve_gib < 0 or a.interval <= 0 or not a.command:
        parser.error("invalid disk guard arguments")
    a.evidence.mkdir(parents=True, exist_ok=True)
    limit = a.reserve_gib * 1024**3
    paths = [Path.cwd(), Path.home(), Path("/"), Path(os.environ.get("RUNNER_TEMP", "/tmp"))]
    def sample():
        by_device = {}
        for p in paths:
            by_device.setdefault(p.stat().st_dev, p)
        values = [(str(p), shutil.disk_usage(p).free) for p in by_device.values()]
        with (a.evidence / "disk.log").open("a") as f:
            f.write(time.strftime("%FT%TZ", time.gmtime()) + " " +
                    " ".join(f"{p}={n//(1024**2)}MiB" for p,n in values) + "\n")
        return all(n >= limit for _, n in values)
    def blocked():
        message = f"DISK_GUARD: less than {a.reserve_gib:g} GiB free; phase stopped before ENOSPC"
        print(message, flush=True)
        (a.evidence / "disk-blocked.txt").write_text(message + "\n")
        return 75
    if not sample():
        return blocked()
    cmd = a.command[1:] if a.command[0] == "--" else a.command
    proc = subprocess.Popen(cmd, start_new_session=True)
    try:
        while proc.poll() is None:
            if not sample():
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                return blocked()
            time.sleep(a.interval)
        if not sample():
            return blocked()
        return proc.returncode if proc.returncode >= 0 else 128 - proc.returncode
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()

if __name__ == "__main__":
    raise SystemExit(main())
