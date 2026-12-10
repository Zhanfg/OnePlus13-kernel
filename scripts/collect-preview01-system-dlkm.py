#!/usr/bin/env python3
"""Collect selected signed modules from the exact 4K OEM system_dlkm image."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from importlib.util import spec_from_file_location, module_from_spec
spec=spec_from_file_location("preview_oem_audit",Path(__file__).with_name("audit-preview01-oem.py"))
audit=module_from_spec(spec)
spec.loader.exec_module(audit)

IMAGE="system_dlkm.flatten.ext4.img"
MAX_MODULE=32*1024*1024

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def collect(dist,out,expected,debugfs="debugfs"):
    wanted={Path(path).name for path in expected}
    if len(wanted)!=len(expected) or not wanted or any(not re.fullmatch(r"[\w.-]+\.ko",x) for x in wanted):
        raise ValueError("empty, invalid, or ambiguous required module lock")
    out.mkdir(exist_ok=True)
    (out/"modules").mkdir(exist_ok=True)
    image=dist/IMAGE
    if not image.is_file() or image.is_symlink():
        (out/"optional-module-inventory.json").write_text(json.dumps(dict.fromkeys(sorted(wanted),[]))+"\n")
        raise ValueError(f"missing exact OEM system_dlkm output {IMAGE}")
    with image.open("rb") as f:
        f.seek(1080)
        if f.read(2)!=b"\x53\xef":
            raise ValueError("expected flattened ext4, not sparse input or another image type")
    locations={}
    inventory={}
    issues=[]
    with tempfile.TemporaryDirectory(prefix="charon-dlkm-") as raw:
        temp=Path(raw)
        r=subprocess.run([debugfs,"-R",f"rdump / {temp}",str(image)],capture_output=True,text=True,timeout=180)
        lines=r.stderr.splitlines()
        if r.returncode or r.stdout.strip() or any("debugfs " not in line for line in lines if line.strip()):
            raise ValueError(f"debugfs did not cleanly extract the exact source image: {r.stderr[:600]}")
        files={k:[] for k in wanted}
        # Path.rglob does not recurse into symlinked directories.
        for path in sorted(temp.rglob("*.ko")):
            if path.name in wanted and path.is_file() and not path.is_symlink():
                files[path.name].append(path)
        for name, candidates in sorted(files.items()):
            locations[name]=[p.relative_to(temp).as_posix() for p in candidates]
            digests=[]
            for path in candidates:
                if not 0 < path.stat().st_size <= MAX_MODULE:
                    issues.append("invalid module size: "+name)
                    continue
                with path.open("rb") as f:
                    data=f.read(MAX_MODULE+1)
                digests.append(hashlib.sha256(data).hexdigest())
                if not (data[:6]==b"\x7fELF\x02\x01" and data[16:20]==b"\x01\x00\xb7\x00"
                        and audit.module_trailer(data)):
                    issues.append("missing AArch64 ELF or structural signature: "+name)
            inventory[name]=sorted(set(digests))
            if len(candidates)!=1:
                issues.append("missing or ambiguous in exact system_dlkm: "+name)
            elif not any(problem.endswith(": "+name) for problem in issues):
                shutil.copyfile(candidates[0],out/"modules"/name)
    (out/"optional-module-inventory.json").write_text(json.dumps(inventory,indent=2)+"\n")
    report={"system_dlkm":IMAGE,"system_dlkm_sha256":sha(image),"module_paths":locations,
            "errors":issues,"flashable":False,"cryptographic_trust_verified":False}
    return report

def main():
    dist,out,lock,report=map(Path,sys.argv[1:])
    try:
        result=collect(dist,out,json.loads(lock.read_text())["required_new_modules"])
    except (ValueError,OSError,subprocess.SubprocessError) as e:
        report.write_text(json.dumps({"errors":[str(e)],"flashable":False},indent=2)+"\n")
        raise SystemExit(str(e))
    report.write_text(json.dumps(result,indent=2)+"\n")
    raise SystemExit(int(bool(result["errors"])))

if __name__=="__main__":
    main()
