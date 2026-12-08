#!/usr/bin/env python3
"""Summarize selected genksyms type records without archiving raw definitions."""
import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import re
import sys

LIMIT = 16 * 1024 * 1024
TASK = "s#task_struct"
SAMPLES = {
    "kernel/sched/core.symtypes": "wake_up_process",
    "kernel/module/version.symtypes": "module_layout",
}
TYPE_NAME = re.compile(r"[a-zA-Z]#[a-zA-Z_][a-zA-Z0-9_]*")


def read_records(path):
    with path.open("rb") as f:
        data = f.read(LIMIT + 1)
    if not data or len(data) > LIMIT:
        raise ValueError(f"{path.name}: empty or oversized evidence")
    result = {}
    for line in data.decode("utf-8").splitlines():
        parts = line.split()
        if parts and parts[0] == "override":
            parts.pop(0)
        if len(parts) < 2 or parts[0] in result:
            raise ValueError(f"{path.name}: malformed or duplicate type entry")
        result[parts[0]] = parts[1:]
    return result


def find_reference(records, start, target):
    parents = {start: None}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        if current == target:
            path = []
            while current is not None:
                path.append(current)
                current = parents[current]
            return path[::-1]
        for token in records[current]:
            if TYPE_NAME.fullmatch(token) and token in records and token not in parents:
                parents[token] = current
                queue.append(token)
    return None


def summarize(path, export):
    records = read_records(path)
    if export not in records:
        raise ValueError(f"{path.name}: expected export not found: {export}")
    chain = find_reference(records, export, TASK)
    task = records.get(TASK)
    if export == "wake_up_process" and (chain is None or not task or "{" not in task):
        raise ValueError("scheduler export must reference a complete task_struct record")
    return {
        "export": export,
        "type_reference_path": chain,
        "task_struct_definition_sha256": (
            hashlib.sha256(" ".join(task).encode("utf-8")).hexdigest() if task else None
        ),
        "task_struct_mentions_sysvshm": "sysvshm" in task if task else None,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("symtypes", type=Path)
    args = p.parse_args()
    try:
        report = {name: summarize(args.symtypes / name, export) for name, export in SAMPLES.items()}
    except (OSError, ValueError) as exc:
        print(f"Invalid symtypes evidence: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "schema_version": 1, "scope": "genksyms records only; no layout or KMI acceptance",
        "files": report,
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
