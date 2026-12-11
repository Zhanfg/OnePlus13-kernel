#!/usr/bin/env python3
"""Retain scoped OEM link tables from the actual 4K dist runfiles, never a flat/16K substitute."""
import hashlib
from pathlib import Path, PurePosixPath
import re

CACHE_ID = re.compile(r"[a-f0-9]{32}\Z")
CONFIG = re.compile(r"[A-Za-z0-9_.+-]+\Z")
TARGETS = {"common": ("common", "kernel_aarch64"),
           "msm": ("msm-kernel", "sun_perf")}
LIMIT = 16 * 1024 * 1024


def evidence_bytes(path):
    with path.open("rb") as f:
        data = f.read(LIMIT + 1)
    if not 0 < len(data) <= LIMIT:
        raise ValueError("empty or oversize output")
    return data


def find_dist_manifests(cache):
    """Bounded to the real build cache and the exact top-level 4K dist."""
    if not cache.is_dir():
        return []
    roots = [root / "execroot" / "_main" for root in cache.iterdir()
             if CACHE_ID.fullmatch(root.name) and not root.is_symlink()]
    if len(roots) > 16:
        raise ValueError("too many Bazel output bases")
    results = []
    for root in sorted(roots):
        base = root / "bazel-out"
        if not base.is_dir() or not base.resolve().is_relative_to(root.resolve()):
            continue
        configs = [d for d in base.iterdir() if CONFIG.fullmatch(d.name) and not d.is_symlink()]
        if len(configs) > 64:
            raise ValueError("too many Bazel configured output directories")
        for config in sorted(configs):
            d = config / "bin" / "msm-kernel"
            for manifest in (d / "sun_perf_dist.runfiles_manifest", d / "sun_perf_dist.runfiles" / "MANIFEST"):
                if manifest.is_file() and manifest.resolve().is_relative_to(root.resolve()):
                    results.append((root, manifest))
    return results


def select(root, raw, target):
    """Map the exact logical runfile to an exact configured artifact path."""
    logical = PurePosixPath(*target, "Module.symvers")
    result = set()
    for row in raw.decode("utf-8").splitlines():
        # Safe, normal Bazel runfile names here have no escaped whitespace.
        # Exact key components prevent sun16k_perf/kernel_aarch64_16k substitution.
        key, sep, value = row.partition(" ")
        key_parts = PurePosixPath(key).parts
        if (len(key_parts) != len(logical.parts) + 1 or not CONFIG.fullmatch(key_parts[0])
                or key_parts[0] == ".." or key_parts[1:] != logical.parts or not sep):
            continue
        if not value or any(c.isspace() for c in value):
            raise ValueError("ambiguous configured artifact path")
        p = Path(value)
        if p.is_absolute():
            p = p.relative_to(root)
        parts = p.parts
        if (len(parts) != 3 + len(logical.parts) or parts[0] != "bazel-out"
                or not CONFIG.fullmatch(parts[1]) or parts[2] != "bin"
                or parts[3:] != logical.parts):
            raise ValueError("manifest names a different target output")
        assigned = (root / p).resolve(strict=True)
        if assigned != root.resolve() / p or not assigned.is_file():
            raise ValueError("artifact is absent or aliases a different configured output")
        result.add((root, p.as_posix(), assigned))
    return result


def capture(cache, destination, parse_symvers):
    receipts = {}
    for scope in TARGETS:
        (destination / f"{scope}-4k.Module.symvers").unlink(missing_ok=True)
    try:
        manifests = [(root, path, evidence_bytes(path)) for root, path in find_dist_manifests(cache)]
    except (OSError, ValueError) as e:
        manifests, manifest_error = [], type(e).__name__
    else:
        manifest_error = None
    for scope, target in TARGETS.items():
        report = {
            "label": f"//{target[0]}:{target[1]}",
            "originating_dist": "//msm-kernel:sun_perf_dist",
            "dist_manifests_read": len(manifests),
            "capture_scope": "exact 4K dist runfiles; no baseline or device KMI claim",
        }
        try:
            if manifest_error is not None:
                raise ValueError("could not read exact 4K dist manifests")
            candidates = set()
            for root, _, raw in manifests:
                candidates.update(select(root, raw, target))
            report["matching_output_paths"] = len(candidates)
            if len(candidates) != 1:
                report["distinct_parseable_tables"] = 0
                report["reason"] = "absent" if not candidates else "ambiguous configuration"
            else:
                root, relative, file = next(iter(candidates))
                data = evidence_bytes(file)
                parsed = parse_symvers(data)
                report.update(distinct_parseable_tables=1, configured_output_path=relative,
                              source_manifest_sha256=sorted({hashlib.sha256(raw).hexdigest()
                                    for r, _, raw in manifests if r == root and
                                    (root, relative, file) in select(root, raw, target)}),
                              retained_sha256=hashlib.sha256(data).hexdigest(), rows=len(parsed))
                (destination / f"{scope}-4k.Module.symvers").write_bytes(data)
        except (OSError, ValueError):
            report["distinct_parseable_tables"] = 0
            report.pop("retained_sha256",None)
            report["reason"] = "manifest or linked output invalid"
        receipts[scope] = report
    return receipts
