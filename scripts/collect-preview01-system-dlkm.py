#!/usr/bin/env python3
"""Collect selected signed modules from the exact 4K OEM system_dlkm image."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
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


# debugfs rdump tries to apply every inode's UID/GID even in read-only mode.
# Enumerate read-only directory records, then dump only the selected regular
# inodes without -p. Never mount, chown, or traverse a symlink.
DIR_ENTRY=re.compile(r"/([0-9]+)/([0-7]{6})/[0-9]+/[0-9]+/([^/\x00-\x1f\x7f]+)/([0-9]*)/")
DEBUGFS_BANNER=re.compile(r"debugfs [0-9][^\r\n]*")

def run_debugfs(debugfs,image,request,cwd):
    r=subprocess.run([debugfs,"-R",request,str(image)],cwd=cwd,capture_output=True,text=True,timeout=30)
    errors=[line for line in r.stderr.splitlines() if line.strip() and not DEBUGFS_BANNER.fullmatch(line)]
    if r.returncode or errors:
        raise ValueError(f"debugfs failed {request!r}: {r.stderr[:600]}")
    return r.stdout

def locate_modules(debugfs,image,temp,wanted):
    stack=[(2,Path("."))]
    visited=set()
    files={} if wanted is None else {name:[] for name in wanted}
    entries=0
    while stack:
        inode,parent=stack.pop()
        if inode in visited or len(visited)>=1024 or len(parent.parts)>24:
            raise ValueError("ambiguous or excessive ext4 directory traversal")
        visited.add(inode)
        listing=run_debugfs(debugfs,image,f"ls -p <{inode}>",temp)
        for row in listing.splitlines():
            if not row.strip():
                continue
            entries+=1
            if entries>100000:
                raise ValueError("excessive ext4 directory listing")
            if row=="/0/000000/0/0//0/":  # unused directory record
                continue
            m=DIR_ENTRY.fullmatch(row)
            if not m:
                raise ValueError("unrecognized ext4 directory listing")
            node,mode,name,size=m.groups()
            if name in (".",".."):
                continue
            node,mode=int(node),int(mode,8)
            if not 0 < node <= 0xffffffff:
                raise ValueError("invalid ext4 inode")
            path=parent/name
            if (wanted is not None and name in wanted) or (
                    wanted is None and re.fullmatch(
                        r"[\w.-]+\.ko(?:[.](?:gz|xz|zst))?|modules\.(?:load(?:[.][\w-]+)?|dep|softdep|alias|builtin|options|blocklist)",
                        name, flags=re.ASCII)):
                files.setdefault(name, []).append((path,node,mode,int(size) if size else 0))
            if stat.S_ISDIR(mode):
                stack.append((node,path))
    return files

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
        files=locate_modules(debugfs,image.resolve(),temp,wanted)
        for name,candidates in sorted(files.items()):
            locations[name]=[p.as_posix() for p,_,_,_ in candidates]
            inventory[name]=[]
            if len(candidates)!=1:
                issues.append("missing or ambiguous in exact system_dlkm: "+name)
                continue
            _,inode,mode,size=candidates[0]
            if not stat.S_ISREG(mode) or not 0<size<=MAX_MODULE:
                issues.append("invalid module file type or size: "+name)
                continue
            filename=f"module-{inode}"
            path=temp/filename
            if path.exists():
                raise ValueError("required modules share an inode")
            stdout=run_debugfs(debugfs,image.resolve(),f"dump <{inode}> {filename}",temp)
            if stdout.strip() or path.is_symlink() or not path.is_file() or path.stat().st_size!=size:
                raise ValueError(f"debugfs did not dump the exact regular inode for {name}")
            with path.open("rb") as f:
                data=f.read(MAX_MODULE+1)
            inventory[name]=[hashlib.sha256(data).hexdigest()]
            if not (data[:6]==b"\x7fELF\x02\x01" and data[16:20]==b"\x01\x00\xb7\x00"
                    and audit.module_trailer(data)):
                issues.append("missing AArch64 ELF or structural signature: "+name)
                continue
            shutil.copyfile(path,out/"modules"/name)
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
