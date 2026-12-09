#!/usr/bin/env python3
"""Compare 4K CI evidence without needing kernel binaries."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

SHA256_LINE = re.compile(r"([0-9a-f]{64})  (.+)")
REQUIRED = ("resolved.xml", "final.config", "vmlinux.symvers")
OPTIONAL = "Module.symvers"
ELF_REPORT = "vmlinux-sections.json"
ELF_SECTIONS = (".text", ".rodata", ".notes", ".init.text", ".init.rodata",
                ".data", ".BTF", ".note.gnu.build-id")



def read(directory, name, *, max_bytes=16 * 1024 * 1024):
    path = directory / name
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"{path}: expected a regular evidence file")
    with path.open("rb") as file:
        content = file.read(max_bytes + 1)
    if not content or len(content) > max_bytes:
        raise ValueError(f"{path}: empty or oversized evidence file")
    return content


def field(directory, name, *, max_bytes=4096):
    return read(directory, name, max_bytes=max_bytes).decode("utf-8").rstrip("\n")


def recorded_digest(directory, name):
    match = SHA256_LINE.fullmatch(field(directory, name + ".sha256"))
    if not match or match[2].split("/")[-1] != name:
        raise ValueError(f"{directory / (name + '.sha256')}: invalid or wrong target")
    return match[1]


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def read_elf_report(directory):
    path = directory / ELF_REPORT
    if not path.exists() and not path.is_symlink():
        return None
    obj = json.loads(field(directory, ELF_REPORT, max_bytes=16 * 1024),
                     object_pairs_hook=unique_keys)
    if (not isinstance(obj, dict) or set(obj) != {"schema_version", "sections"}
            or type(obj["schema_version"]) is not int or obj["schema_version"] != 1):
        raise ValueError(f"{path}: invalid ELF report schema")
    sections = obj["sections"]
    if not isinstance(sections, dict) or set(sections) != set(ELF_SECTIONS):
        raise ValueError(f"{path}: invalid ELF section names")
    for name, value in sections.items():
        if value is None and name not in (".text", ".rodata"):
            continue
        if (not isinstance(value, dict) or set(value) != {"bytes", "sha256"}
                or type(value["bytes"]) is not int or value["bytes"] < 0
                or not isinstance(value["sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", value["sha256"])
                or (name in (".text", ".rodata") and value["bytes"] == 0)):
            raise ValueError(f"{path}: invalid section record: {name}")
    return sections


def compare_elf_reports(left, right):
    if left is None and right is None:
        return None
    rows = {}
    for name in ELF_SECTIONS:
        a = left[name] if left is not None else None
        b = right[name] if right is not None else None
        if left is None or right is None or a is None and b is None:
            result = "not_comparable"
        else:
            result = "match" if a == b else "different"
        rows[name] = {"left": a, "right": b, "result": result}
    return rows


def load(directory):
    meta = {name: field(directory, name) for name in (
        "control.sha", "build-profile.txt", "common-build-target.txt", "sync.ok"
    )}
    if not re.fullmatch(r"[0-9a-f]{40}", meta["control.sha"]):
        raise ValueError(f"{directory}: invalid control commit")
    if meta["sync.ok"] != meta["control.sha"]:
        raise ValueError(f"{directory}: sync and control commits disagree")
    if (meta["build-profile.txt"], meta["common-build-target.txt"]) != (
        "candidate-common", "//common:kernel_aarch64"
    ):
        raise ValueError(f"{directory}: expected the isolated 4K candidate profile")
    names = REQUIRED
    if any((directory / (OPTIONAL + suffix)).exists() or
           (directory / (OPTIONAL + suffix)).is_symlink()
           for suffix in ("", ".sha256")):
        names += (OPTIONAL,)
    for name in names:
        digest = hashlib.sha256(read(directory, name)).hexdigest()
        if name.endswith(".symvers") and digest != recorded_digest(directory, name):
            raise ValueError(f"{directory / name}: checksum mismatch")
        meta[name] = digest
    # The actual Image is deliberately absent; compare the producer's claims only.
    meta["reported_image_sha256"] = recorded_digest(directory, "Image")
    meta["elf_sections"] = read_elf_report(directory)
    return meta


def compare(left, right):
    fields = ("control.sha", "resolved.xml", "final.config", "vmlinux.symvers",
              OPTIONAL, "reported_image_sha256")
    rows = {}
    for field_name in fields:
        a, b = left.get(field_name), right.get(field_name)
        rows[field_name] = {
            "left": a, "right": b,
            "result": "not_comparable" if a is None or b is None else
                      "match" if a == b else "different",
        }
    return rows



OEM_MANIFEST = "6c6535f21be0adad0f5358cd83c74656f5f81bee8a384416099bcccfe865eecb"
OEM_IMAGE = "/kernel_platform/out/msm-kernel-sun-perf/dist/Image"
DMA_OPTION = b"CONFIG_ARCH_HAS_BATCHED_DMA_SYNC"
REPLAY_DIGESTS = {
    "hibernate": "89c050e5f3041359443ce0ce94c463772f626b58184afed6dd74cc3f0391e6e1",
    "dma": "d763363fa9180c15e2d10f974c814844fe478de9c6e33f5810452563e6d28a08",
}
OEM_PROFILES = {
    "official-control": (),
    "official-hibernate-control": ("hibernate",),
    "official-dma-control": ("dma",),
    "official-hibernate-dma-control": ("hibernate", "dma"),
}


def load_oem(directory):
    control = field(directory, "control.sha")
    if re.fullmatch(r"[0-9a-f]{40}", control) is None or field(directory, "sync.ok") != control:
        raise ValueError(f"{directory}: invalid or unpaired control commit")
    profile = field(directory, "build-profile.txt")
    if profile not in OEM_PROFILES:
        raise ValueError(f"{directory}: unexpected OEM profile")
    if hashlib.sha256(read(directory, "resolved.xml")).hexdigest() != OEM_MANIFEST:
        raise ValueError(f"{directory}: not the pinned official resolved manifest")
    image = SHA256_LINE.fullmatch(field(directory, "Image.sha256"))
    if not image or not image[2].endswith(OEM_IMAGE):
        raise ValueError(f"{directory}: Image evidence is not from the 4K OEM dist")
    config = read(directory, "final.config", max_bytes=1024 * 1024)
    lines = config.splitlines(keepends=True)

    def declarations(key):
        return [line.rstrip(b"\r\n") for line in lines
                if line.startswith(key + b"=") or line.rstrip(b"\r\n") == b"# " + key + b" is not set"]

    for key in (b"CONFIG_ARM64_4K_PAGES", b"CONFIG_SCHED_CLASS_EXT", b"CONFIG_MODVERSIONS",
                b"CONFIG_MODULE_SIG", b"CONFIG_MODULE_SIG_PROTECT", b"CONFIG_SECURITY_SELINUX"):
        if declarations(key) != [key + b"=y"]:
            raise ValueError(f"{directory}: expected unique {key.decode()}=y")
    dma = "dma" in OEM_PROFILES[profile]
    if declarations(DMA_OPTION) != ([DMA_OPTION + b"=y"] if dma else []):
        raise ValueError(f"{directory}: invalid DMA declaration for profile")
    if dma:
        config = b"".join(line for line in lines if line.rstrip(b"\r\n") != DMA_OPTION + b"=y")

    replay = {}
    for kind, expected in REPLAY_DIGESTS.items():
        name = f"{kind}-transplant-blobs.tsv"
        path = directory / name
        if kind in OEM_PROFILES[profile]:
            digest = hashlib.sha256(read(directory, name, max_bytes=8192)).hexdigest()
            if digest != expected:
                raise ValueError(f"{directory}: unexpected {kind} replay digest")
            replay[kind] = digest
        elif path.exists() or path.is_symlink():
            raise ValueError(f"{directory}: unexpected {kind} replay file")
    exports = read(directory, "Module.symvers")
    if hashlib.sha256(exports).hexdigest() != recorded_digest(directory, "Module.symvers"):
        raise ValueError(f"{directory}: Module.symvers checksum mismatch")
    modules_load = read(directory, "modules.load", max_bytes=1024 * 1024)
    return {
        "control": control, "profile": profile, "config": config,
        "exports": exports, "modules_load": modules_load, "replay": replay,
        "reported_image_sha256": image[1],
    }


def compare_oem(left, right):
    if left["profile"] != "official-control" or right["profile"] == "official-control":
        raise ValueError("expected official-control baseline followed by an official transplant profile")
    comparisons = {
        "config_except_expected_dma_option": left["config"] == right["config"],
        "module_symvers_bytes": left["exports"] == right["exports"],
        "modules_load_bytes": left["modules_load"] == right["modules_load"],
    }
    return {
        "mode": "official-transplants",
        "scope": "Pinned ColorOS 16 OEM text-evidence comparison, not independent Image "
                 "verification, target KMI, runtime, or release acceptance.",
        "artifact_zip_digests_verified": False,
        "resolved_manifest_sha256": OEM_MANIFEST,
        "left": {key: left[key] for key in ("control", "profile", "reported_image_sha256")},
        "right": {key: right[key] for key in ("control", "profile", "reported_image_sha256")},
        "replayed_source_digests": right["replay"],
        "export_rows": {"left": len(left["exports"].splitlines()),
                        "right": len(right["exports"].splitlines())},
        "comparisons": {name: "match" if ok else "different" for name, ok in comparisons.items()},
    }, int(not all(comparisons.values()))


MEMORY_STOCK_DEFCONFIG = "9d7fc2a7515e8849bce3fb0e66cae98c2a2d6397"
MEMORY_CONFIG_DELTA = {
    b"CONFIG_ZRAM_DEF_COMP_LZORLE": (b"y", b"n"),
    b"CONFIG_ZRAM_DEF_COMP_LZ4": (b"n", b"y"),
    b"CONFIG_ZRAM_DEF_COMP": (b'"lzo-rle"', b'"lz4"'),
}


def resolved_projects(raw):
    root = ET.fromstring(raw)
    if root.tag != "manifest":
        raise ValueError("expected resolved Repo manifest")
    defaults = root.findall("default")
    if len(defaults) != 1:
        raise ValueError("expected one Repo default")
    remotes = {}
    for node in root.findall("remote"):
        attrs = dict(node.attrib)
        name = attrs.pop("name", None)
        if not name or not attrs.get("fetch") or name in remotes:
            raise ValueError("invalid or duplicate Repo remote")
        remotes[name] = attrs
    projects = {}
    default = dict(defaults[0].attrib)
    for node in root.findall("project"):
        attrs = dict(node.attrib)
        path = attrs.pop("path", attrs.get("name"))
        if path == "./":
            path = "."
        remote = attrs.pop("remote", default.get("remote"))
        if (not path or not attrs.get("name") or not re.fullmatch(r"[0-9a-f]{40}", attrs.get("revision", ""))
                or remote not in remotes or path in projects):
            raise ValueError("invalid or duplicate pinned Repo project")
        links = [(child.tag, dict(child.attrib)) for child in node]
        if any(tag not in ("copyfile", "linkfile") for tag, _ in links):
            raise ValueError("unexpected nested Repo project element")
        projects[path] = (attrs, remotes[remote], links)
    if len(projects) != 35:
        raise ValueError("expected the original 35 OEM projects")
    if any(node.tag not in ("default", "remote", "project") for node in root):
        raise ValueError("unexpected resolved manifest element")
    # An unused remote entry does not change any of the resolved projects.
    return default, projects


def memory_config(raw):
    result = {}
    for line in raw.splitlines():
        if line.startswith(b"CONFIG_") and b"=" in line:
            key, value = line.split(b"=", 1)
        elif line.startswith(b"# CONFIG_") and line.endswith(b" is not set"):
            key, value = line.split()[1], b"n"
        else:
            continue
        if key in result:
            raise ValueError(f"duplicate config key: {key.decode()}")
        result[key] = value
    return result


def compare_oem_memory(baseline, candidate):
    left = load_oem(baseline)
    if left["profile"] != "official-control" or field(candidate, "profile.txt") != "memory-lz4":
        raise ValueError("expected official-control then memory-lz4")
    control = field(candidate, "control.sha")
    if not re.fullmatch(r"[0-9a-f]{40}", control):
        raise ValueError("invalid memory build control SHA")
    if resolved_projects(read(baseline, "resolved.xml")) != resolved_projects(read(candidate, "resolved.xml")):
        raise ValueError("memory build does not resolve to the official paired project set")
    original = read(candidate, "oem.gki_defconfig", max_bytes=1024 * 1024)
    blob = hashlib.sha1(f"blob {len(original)}\0".encode() + original).hexdigest()
    if blob != MEMORY_STOCK_DEFCONFIG:
        raise ValueError("unexpected original OEM defconfig blob")
    lines = read(candidate, "memory-config.diff", max_bytes=16 * 1024).splitlines()
    diff_headers = [line for line in lines if line.startswith((b"diff --git ", b"--- ", b"+++ "))]
    cfgpath = b"arch/arm64/configs/gki_defconfig"
    if diff_headers != [b"diff --git a/" + cfgpath + b" b/" + cfgpath,
                        b"--- a/" + cfgpath, b"+++ b/" + cfgpath]:
        raise ValueError("memory patch path changed")
    delta_lines = [line for line in lines if line.startswith((b"+", b"-")) and line not in diff_headers]
    if delta_lines != [b"+CONFIG_ZRAM_DEF_COMP_LZ4=y"]:
        raise ValueError("unexpected memory source diff")
    image = SHA256_LINE.fullmatch(field(candidate, "Image.sha256"))
    if not image or not image[2].endswith(OEM_IMAGE):
        raise ValueError("memory Image evidence is not from the 4K OEM dist")
    arch = b"CONFIG_ARM64_4K_PAGES"
    old = memory_config(left["config"])
    new = memory_config(read(candidate, "final.config", max_bytes=1024 * 1024))
    if new.get(arch) != b"y":
        raise ValueError("memory Image does not report 4K pages")
    changes = {key: (old.get(key), new.get(key)) for key in sorted(old.keys() | new.keys())
               if old.get(key) != new.get(key)}
    exports = read(candidate, "Module.symvers")
    modules_load = read(candidate, "modules.load", max_bytes=1024 * 1024)
    comparisons = {
        "resolved_35_projects": True,
        "only_expected_memory_config_delta": changes == MEMORY_CONFIG_DELTA,
        "module_symvers_bytes": left["exports"] == exports,
        "modules_load_bytes": left["modules_load"] == modules_load,
    }
    return {
        "mode": "official-memory-118",
        "scope": "Pinned OEM 4K build text evidence only; not 16K configuration, Image bytes, "
                 "runtime, target KMI, or release acceptance.",
        "artifact_zip_digests_verified": False,
        "control_sha": [left["control"], control],
        "reported_image_sha256": [left["reported_image_sha256"], image[1]],
        "export_rows": [len(data.splitlines()) for data in (left["exports"], exports)],
        "export_table_sha256": [hashlib.sha256(data).hexdigest() for data in (left["exports"], exports)],
        "config_delta": {key.decode(): [v.decode() if v is not None else None for v in values]
                         for key, values in changes.items()},
        "comparisons": {name: "match" if ok else "different" for name, ok in comparisons.items()},
    }, int(not all(comparisons.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    lane = parser.add_mutually_exclusive_group()
    lane.add_argument("--official-transplants", action="store_true",
                      help="compare verified local OEM transplant evidence")
    lane.add_argument("--official-memory-118", action="store_true",
                      help="compare stock vs memory-lz4 paired OEM 4K evidence")
    args = parser.parse_args()
    try:
        if args.official_memory_118:
            report, status = compare_oem_memory(args.left, args.right)
            print(json.dumps(report, indent=2))
            return status
        if args.official_transplants:
            report, status = compare_oem(load_oem(args.left), load_oem(args.right))
            print(json.dumps(report, indent=2))
            return status
        left, right = load(args.left), load(args.right)
        rows = compare(left, right)
        sections = compare_elf_reports(left["elf_sections"], right["elf_sections"])
    except (OSError, ValueError, ET.ParseError) as exc:
        print(f"Invalid evidence: {exc}", file=sys.stderr)
        return 2
    report = {
        "comparisons": rows,
        "scope": "Local text evidence and CI-reported Image hashes only; "
                 "not independent Image, KMI, runtime, or reproducibility verification.",
    }
    if sections is not None:
        report["reported_elf_sections"] = sections
        report["elf_scope"] = "CI-reported section sizes and hashes; ELF bytes are not archived."
    print(json.dumps(report, indent=2))
    return int(any(row["result"] == "different"
                   for group in (rows, sections or {}) for row in group.values()))


if __name__ == "__main__":
    sys.exit(main())
