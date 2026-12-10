#!/usr/bin/env python3
"""Fail-closed default-off Common ABI replay against exact Batch 03 evidence."""
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "preflight"))
from runner import read_config

def config_delta(old, new):
    required = dict.fromkeys(("ARM64_4K_PAGES", "ZRAM_DEF_COMP_LZ4", "MODVERSIONS",
                              "MODULE_SIG", "MODULE_SIG_PROTECT", "MODULE_SIG_ALL", "SECURITY_SELINUX"), "y")
    required.update(ZRAM="m", ZRAM_DEF_COMP='"lz4"')
    for flag, value in required.items():
        if any(d.get("CONFIG_" + flag) != value for d in (old, new)):
            raise ValueError(f"required stock config {flag} must be {value}")
    optional = re.compile(r"CONFIG_(?:ZRAM_CHARON_\w+|CHARON_\w+|CRYPTO_LZ4KD|CRYPTO_ZSTD_PAGE|LZ4KD(?:_\w+)?)\Z")
    disabled_only = {name for name, value in new.items()
                     if name not in old and value == "n" and optional.fullmatch(name)}
    for name in old.keys() | new.keys():
        if optional.fullmatch(name) and any(d.get(name, "n") != "n" for d in (old, new)):
            raise ValueError("default-off feature active: " + name)
    return sorted(k for k in old.keys() | new.keys() if k not in disabled_only and old.get(k) != new.get(k))

def compiler(path):
    rows = {}
    for line in path.read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        name = Path(name).name
        if name in rows or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("invalid compiler identity")
        rows[name] = digest
    if rows.keys() != {"clang","ld.lld"}:
        raise ValueError("missing clang or linker identity")
    return rows

def inventory(path):
    rows = path.read_text().splitlines()
    if not rows or len(set(rows)) != len(rows):
        raise ValueError("empty or ambiguous " + path.name)
    return set(rows)

def parse_exports(path):
    # Match the project's established strict CRC/owner/type/namespace parser.
    import importlib.util
    spec = importlib.util.spec_from_file_location("symvers_compare", Path(__file__).with_name("compare-kmi-symbols.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.parse_symvers(path.read_bytes())

def phase_config(base, new):
    if (base/"common.sha").read_text().strip() != "ab4df8735cbb11cb72044bc48949f349ca04c8d1":
        raise ValueError("wrong Batch 03 reference")
    if (new/"common.sha").read_text().strip() != "5942ef2287e983137d97db5b575dea36ca5608f7":
        raise ValueError("wrong Memory Preview 02 source")
    if compiler(base/"compiler.sha256") != compiler(new/"compiler.sha256"):
        raise ValueError("compiler fingerprints disagree")
    for f in ("clang.txt", "lld.txt", "mode.txt", "profile.txt", "tune.txt"):
        if (base/f).read_text() != (new/f).read_text():
            raise ValueError("replay inputs differ: " + f)
    changes = config_delta(read_config(base/"final.config"), read_config(new/"final.config"))
    result = {"configuration_differences":changes, "compiler":compiler(new/"compiler.sha256")}
    if changes:
        print(json.dumps(result, sort_keys=True))
        raise ValueError("production config differs")

def main():
    phase, b, n = sys.argv[1:]
    base, new = Path(b), Path(n)
    phase_config(base, new)
    if phase == "config":
        return
    if phase != "linked":
        raise ValueError("unknown comparison phase")
    if read_config(new/"image.config") != read_config(new/"final.config"):
        raise ValueError("built image disagrees with checked config")
    result = {"scope":"Common only; not target-OEM KMI or device acceptance", "export_sets":{},
              "module_lists":{}, "flashable":False, "target_oem_abi_verified":False}
    failed = False
    for name in ("Module.symvers","vmlinux.symvers"):
        old, cand = parse_exports(base/name), parse_exports(new/name)
        diff = {k: [old.get(k), cand.get(k)] for k in sorted(old.keys() | cand.keys())
                if old.get(k) != cand.get(k)}
        zero = sorted(k for k in old.keys() | cand.keys()
                      if any(d.get(k,{}).get("crc") == "0x00000000" for d in (old,cand)))
        failed |= bool(diff or zero)
        result["export_sets"][name] = {"rows":[len(old), len(cand)], "sha256":[
            hashlib.sha256((d/name).read_bytes()).hexdigest() for d in (base,new)],
            "differences":diff, "unverified_zero_crcs":zero}
    for name in ("modules.order","modules.builtin"):
        old, cand = inventory(base/name), inventory(new/name)
        removed, added = sorted(old-cand), sorted(cand-old)
        failed |= bool(removed or added)
        result["module_lists"][name] = {"rows":[len(old),len(cand)],"removed":removed,"added":added}
    result["passed"] = not failed
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(int(failed))

if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
