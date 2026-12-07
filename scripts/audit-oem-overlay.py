#!/usr/bin/env python3
"""Check committed input identities for three known OnePlus header-overlay failures."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess

FIXTURES = Path(__file__).resolve().parent.parent / "compatibility/oem-overlay-fixtures.json"


def git(repo, *args):
    env = {**os.environ, "GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1",
           "GIT_NO_REPLACE_OBJECTS": "1"}
    return subprocess.run(
        ["git", "-C", repo, *args], check=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, env=env, timeout=30,
    ).stdout


def input_blobs(repo, revision, paths):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("use a full lowercase 40-character commit ID")
    observed = git(repo, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
    if observed != revision:
        raise ValueError("revision must identify a commit, not a tag")
    results = {}
    for row in git(repo, "ls-tree", "-rz", "--full-tree", revision, "--", *sorted(paths)).split(b"\0"):
        if not row:
            continue
        entry, name = row.split(b"\t", 1)
        mode, kind, oid = entry.decode("ascii").split()
        path = name.decode("utf-8", errors="surrogateescape")
        if path in paths and kind == "blob" and mode in ("100644", "100755"):
            results[path] = oid
    return results


def evaluate(spec, common, msm):
    wrapper = {p: msm.get(p) for p in spec["vendor_wrapper"]}
    wrapper_matches = wrapper == spec["vendor_wrapper"]
    groups = {}
    for name, rows in spec["groups"].items():
        inputs = {}
        for path, (origin, official, failed) in rows.items():
            observed = (common if origin == "common" else msm).get(path)
            inputs[path] = {
                "origin": origin, "blob": observed,
                "matches_official": observed == official, "matches_failed": observed == failed,
            }
        if wrapper_matches and all(row["matches_failed"] for row in inputs.values()):
            state = "known-conflict"
        elif wrapper_matches and all(row["matches_official"] for row in inputs.values()):
            state = "official-fixture-match"
        else:
            state = "unknown"
        groups[name] = {"state": state, "inputs": inputs}
    states = {row["state"] for row in groups.values()}
    code = 1 if "known-conflict" in states else 2 if "unknown" in states else 0
    return code, {"wrapper_matches": wrapper_matches, "wrapper_blobs": wrapper, "groups": groups}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--common-repo", required=True)
    parser.add_argument("--common-commit", required=True)
    parser.add_argument("--msm-repo", required=True)
    parser.add_argument("--msm-commit", required=True)
    args = parser.parse_args()
    try:
        spec = json.loads(FIXTURES.read_text(encoding="utf-8"))
        paths = {"common": set(), "msm": set(spec["vendor_wrapper"])}
        for rows in spec["groups"].values():
            for path, (origin, _, _) in rows.items():
                paths[origin].add(path)
        code, result = evaluate(
            spec, input_blobs(args.common_repo, args.common_commit, paths["common"]),
            input_blobs(args.msm_repo, args.msm_commit, paths["msm"]),
        )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"unverified input: {exc.__class__.__name__}\n")
    print(json.dumps({
        "schema": 1, "scope": "committed-input-identities-only",
        "common_commit": args.common_commit, "msm_commit": args.msm_commit,
        "fixture_pins": spec["pins"], "fixture_runs": spec["runs"], **result,
    }, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
