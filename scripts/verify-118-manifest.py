#!/usr/bin/env python3
"""Compare pinned and Repo-resolved source revisions before compiling."""
from pathlib import Path
import re
import sys
from xml.etree import ElementTree


def projects(manifest):
    result = {}
    for node in ElementTree.parse(manifest).getroot().findall("project"):
        name = node.get("name")
        path = node.get("path", name)
        revision = node.get("revision", "")
        # Android Repo serializes the workspace root as ".", not "./".
        # Do not canonicalize any other path change.
        if path == "./":
            path = "."
        if not name or not path or not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("project is missing its name, path, or pinned SHA")
        key = (path, name)
        if key in result:
            raise ValueError(f"duplicate project identity: {path} ({name})")
        result[key] = revision
    if not result:
        raise ValueError("manifest contains no pinned projects")
    return result


def verify(expected, resolved):
    pinned, observed = projects(expected), projects(resolved)
    missing = pinned.keys() - observed.keys()
    added = observed.keys() - pinned.keys()
    moved = {key for key in pinned.keys() & observed.keys() if pinned[key] != observed[key]}
    if missing or added or moved:
        for label, entries in (("missing", missing), ("unexpected", added), ("wrong SHA", moved)):
            for path, name in sorted(entries):
                print(f"{label}: {path} ({name})", file=sys.stderr)
        raise ValueError("pinned source mismatch")
    print(f"Verified {len(pinned)} pinned project revisions.")


if __name__ == "__main__":
    try:
        verify(*map(Path, sys.argv[1:]))
    except (ValueError, OSError, ElementTree.ParseError) as error:
        sys.exit(str(error))
