#!/usr/bin/env python3
"""Stage just the exact default-off OEM Memory Preview 02 source projection."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import urlopen

HEX = re.compile(r"[a-f0-9]{40}\Z")
SAFE = re.compile(r"[A-Za-z0-9._+/-]+\Z")
CFG = "arch/arm64/configs/gki_defconfig"
ALLOWED = ("Documentation/charon/memory/", "drivers/block/zram/", "lib/lz4kd/",
           "tools/testing/charon/memory/")
EXACT = {"crypto/Kconfig","crypto/Makefile","crypto/lz4kd.c","crypto/zstd-page.c",
         "drivers/md/dm.c","include/linux/charon_swap_owner.h","include/linux/device-mapper.h",
         "include/linux/lz4kd.h","include/trace/events/charon_kcompressd.h","lib/Kconfig",
         "lib/Makefile","mm/Kconfig","mm/page_io.c"}


def need(ok,msg):
    if not ok:
        raise ValueError(msg)


def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()


def blob(raw):
    return sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw,usedforsecurity=False).hexdigest()


def fetch(sha,name):
    with urlopen(f"https://raw.githubusercontent.com/Zhanfg/Charon/{sha}/{name}",timeout=30) as r:
        return r.read(1024*1024+1)


def stage(root, lock, load=fetch, expected_count=58):
    root=Path(root).resolve()
    src=lock["source"]
    for key in ("memory_candidate","oem_parent","oem_tree"):
        need(HEX.fullmatch(src[key]),"invalid source pin: "+key)
    for key in ("candidate_commit","candidate_tree","retained_config_blob"):
        need(HEX.fullmatch(lock[key]),"invalid pinned projection: "+key)
    need(git(root,"write-tree")==src["oem_tree"],"baseline OEM index tree disagrees")
    need(not git(root,"diff","--name-only"),"unexpected unstaged OEM source changes")
    need(blob((root/CFG).read_bytes())==lock["retained_config_blob"],"OEM defconfig drift")
    updates={}
    for row in lock["immutable_source_changes"]:
        name=row["path"]
        path=Path(name)
        need(SAFE.fullmatch(name) and not path.is_absolute() and path.as_posix()==name and
             ".." not in path.parts and name not in updates and
             (name in EXACT or name.startswith(ALLOWED)),
             "unexpected projection path: "+name)
        need(row["type"]=="blob" and row["mode"]=="100644" and HEX.fullmatch(row["sha"]),
             "unexpected projection blob or mode: "+name)
        walk=root
        for part in path.parts:
            walk=walk/part
            need(not walk.is_symlink(),"projection may not traverse a symlink: "+name)
        updates[name]=row["sha"]
    need(len(updates)==expected_count,"incomplete exact memory source scope")
    with ThreadPoolExecutor(max_workers=6) as pool:
        content=list(pool.map(lambda n: load(lock["candidate_commit"],n),updates))
    for name,raw in zip(updates,content):
        need(len(raw)<=1024*1024 and blob(raw)==updates[name],"candidate blob drift: "+name)
    for name,raw in zip(updates,content):
        p=root/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(raw)
        p.chmod(0o644)
    git(root,"add","--force","--",*updates)
    need(git(root,"write-tree")==lock["candidate_tree"],"OEM memory source tree changed")
    need(blob((root/CFG).read_bytes())==lock["retained_config_blob"],"projection altered OEM defconfig")
    return lock["candidate_commit"]


if __name__=="__main__":
    try:
        print(stage(sys.argv[2],json.loads(Path(sys.argv[1]).read_text())))
    except (ValueError, OSError,KeyError,IndexError,subprocess.SubprocessError) as e:
        raise SystemExit(f"Rejected memory OEM overlay: {e}") from e
