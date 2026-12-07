#!/usr/bin/env python3
"""Read legacy A/B OTA metadata offline, before any module extraction."""

import argparse
import base64
import hashlib
import json
import re
import sys
import zipfile

METADATA = "META-INF/com/android/metadata"
PROPERTIES = "payload_properties.txt"
PAYLOAD = "payload.bin"
MAX_TEXT = 64 * 1024


def one_entry(archive, name):
    matches = [entry for entry in archive.infolist() if entry.filename == name]
    if len(matches) != 1 or matches[0].is_dir():
        raise ValueError(f"expected exactly one file: {name}")
    entry = matches[0]
    if entry.flag_bits & 1:
        raise ValueError(f"encrypted entry not supported: {name}")
    return entry


def read_properties(archive, name):
    entry = one_entry(archive, name)
    if entry.file_size > MAX_TEXT:
        raise ValueError(f"metadata exceeds size limit: {name}")
    with archive.open(entry) as stream:
        data = stream.read(MAX_TEXT + 1)
    if len(data) != entry.file_size or len(data) > MAX_TEXT:
        raise ValueError(f"invalid metadata length: {name}")
    values = {}
    for line in data.decode("utf-8").splitlines():
        if not line:
            continue
        key, sep, value = line.partition("=")
        if not sep or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", key):
            raise ValueError(f"malformed metadata line in {name}")
        if key in values:
            raise ValueError(f"duplicate key in {name}: {key}")
        values[key] = value
    return values, hashlib.sha256(data).hexdigest()


def declared_sha256(props, key):
    try:
        value = base64.b64decode(props.get(key, ""), validate=True)
    except ValueError as exc:
        raise ValueError(f"invalid {key} encoding") from exc
    if len(value) != 32:
        raise ValueError(f"invalid {key} length")
    return value.hex()


def positive_number(props, key):
    value = props.get(key, "")
    if not re.fullmatch(r"[1-9][0-9]{0,19}", value):
        raise ValueError(f"missing or invalid {key}")
    return int(value)


def inspect(path, device=None, fingerprint=None, incremental=None, no_source=False):
    with zipfile.ZipFile(path) as archive:
        meta, meta_sha = read_properties(archive, METADATA)
        props, props_sha = read_properties(archive, PROPERTIES)
        payload = one_entry(archive, PAYLOAD)
        if meta.get("ota-type") != "AB":
            raise ValueError("metadata does not declare an A/B OTA")
        devices = meta.get("pre-device", "").split("|")
        fingerprints = meta.get("post-build", "").split("|")
        post_incremental = meta.get("post-build-incremental", "")
        if not all(devices) or not all(fingerprints) or not post_incremental:
            raise ValueError("missing device, fingerprint or incremental identity")
        if device and device not in devices:
            raise ValueError("expected device is not declared")
        if fingerprint and fingerprint not in fingerprints:
            raise ValueError("expected fingerprint is not declared")
        if incremental and incremental != post_incremental:
            raise ValueError("expected incremental build does not match")
        source_declared = bool(meta.get("pre-build") or meta.get("pre-build-incremental"))
        if no_source and source_declared:
            raise ValueError("OTA declares a source build; not an independent fixture")
        payload_size = positive_number(props, "FILE_SIZE")
        metadata_size = positive_number(props, "METADATA_SIZE")
        if payload_size != payload.file_size or metadata_size > payload_size:
            raise ValueError("payload sizes disagree")
        with archive.open(payload) as stream:
            if stream.read(4) != b"CrAU":
                raise ValueError("payload does not have A/B payload magic")
        return {
            "scope": "declared-metadata-only", "ota_type": "AB",
            "devices": devices, "post_builds": fingerprints, "post_incremental": post_incremental,
            "security_patch_level": meta.get("post-security-patch-level"),
            "expected_identity_matched": bool(device and (fingerprint or incremental)),
            "source_build_declared": source_declared, "metadata_sha256": meta_sha,
            "payload_properties_sha256": props_sha,
            "payload_size": payload_size, "payload_metadata_size": metadata_size,
            "declared_payload_sha256": declared_sha256(props, "FILE_HASH"),
            "declared_payload_metadata_sha256": declared_sha256(props, "METADATA_HASH"),
            "signature_verified": False, "payload_hash_verified": False,
            "module_imports_verified": False,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ota_zip")
    parser.add_argument("--expect-device", help="exact pre-device token, not a retail name")
    parser.add_argument("--expect-post-build", help="exact post-build fingerprint")
    parser.add_argument("--expect-incremental", help="exact ro.build.version.incremental")
    parser.add_argument("--require-no-source-build", action="store_true")
    args = parser.parse_args()
    try:
        report = inspect(args.ota_zip, args.expect_device, args.expect_post_build,
                         args.expect_incremental, args.require_no_source_build)
    except (OSError, RuntimeError, ValueError, NotImplementedError, zipfile.BadZipFile) as exc:
        print(f"OTA metadata not verified: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
