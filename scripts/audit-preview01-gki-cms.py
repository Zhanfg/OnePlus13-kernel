#!/usr/bin/env python3
"""Verify same-run Charon 6.6 module CMS against certificates in the actual Image."""
import argparse
import json
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import zipfile

MARK = b"~Module signature appended~\n"
SERIAL = re.compile(r"^\s+serialNumber: (0x[0-9a-fA-F]{1,40}|[0-9]{1,49})\s*$", re.M)


def need(ok, message):
    if not ok:
        raise ValueError(message)


def openssl(*args, input=None, check=True):
    return subprocess.run(["openssl", *map(str, args)], input=input,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=check, timeout=15)


def split(module):
    end = len(module) - len(MARK)
    need(end > 12 and module.endswith(MARK), "absent module signature")
    trailer = module[end-12:end]
    size = int.from_bytes(trailer[8:], "big")
    need(trailer[:8] == b"\x00\x00\x02\x00\x00\x00\x00\x00" and
         0 < size <= min(65536, end-13), "invalid module signature trailer")
    return module[:end-12-size], module[end-12-size:end-12]


def serial(sig):
    info = openssl("cms", "-inform", "DER", "-cmsout", "-print", "-in", sig).stdout.decode()
    prefix, _, signers = info.partition("signerInfos:")
    found = SERIAL.findall(signers)
    need(len(found) == 1 and signers.count("d.issuerAndSerialNumber:") == 1 and
         "d.subjectKeyIdentifier:" not in signers and
         re.search(r"^\s+eContent: <ABSENT>\s*$", prefix, re.M),
         "expected detached CMS and one issuer/serial signer")
    value = found[0]
    return int(value, 16 if value.startswith("0x") else 10)


def find_cert(image, issuer_serial):
    length = max(1, (issuer_serial.bit_length()+7)//8)
    key = issuer_serial.to_bytes(length, "big")
    need(length >= 8, "unexpected short candidate signer serial")
    choices, tried = {}, set()
    for k, hit in enumerate(re.finditer(re.escape(key), image)):
        need(k < 128, "too many serial occurrences")
        for offset in range(max(0, hit.start()-96), hit.start()):
            if offset in tried or image[offset:offset+2] != b"\x30\x82":
                continue
            tried.add(offset)
            size = int.from_bytes(image[offset+2:offset+4], "big") + 4
            if not 300 <= size <= 8192 or offset+size > len(image) or hit.end() > offset+size:
                continue
            der = image[offset:offset+size]
            parsed = openssl("x509", "-inform", "DER", "-noout", "-serial", input=der, check=False)
            label = re.fullmatch(rb"serial=([0-9a-fA-F]+)\r?\n", parsed.stdout)
            if not parsed.returncode and label and int(label[1], 16) == issuer_serial:
                # Re-encoding also rejects a valid X.509 prefix with trailing bytes.
                canonical = openssl("x509", "-inform", "DER", "-outform", "DER", input=der).stdout
                if canonical == der:
                    choices.setdefault(der, []).append(offset)
    need(len(choices) == 1, "signer certificate missing or ambiguous in candidate Image")
    return next(iter(choices.items()))


def verify(signature, content, pem):
    return not openssl("cms", "-verify", "-binary", "-inform", "DER", "-in", signature,
                       "-content", content, "-certfile", pem, "-nointern", "-noverify",
                       "-out", "/dev/null", check=False).returncode


def audit(z, image, manifest, sha):
    entries = {f"gki-cohort/modules/{name}": meta["sha256"]
               for name, meta in manifest["modules"].items()}
    certs, receipts, failures, controls = {}, {}, {}, []
    with tempfile.TemporaryDirectory(prefix="charon-cohort-cms-") as folder:
        d = Path(folder)
        sig, body = d/"module.der", d/"module.body"
        for member, expected in sorted(entries.items()):
            try:
                module = z.read(member)
                need(sha(module) == expected, "module changed since inventory verification")
                payload, detached = split(module)
                sig.write_bytes(detached)
                body.write_bytes(payload)
                issuer_serial = serial(sig)
                key = f"{issuer_serial:X}"
                if key not in certs:
                    der, offsets = find_cert(image, issuer_serial)
                    pem_data = openssl("x509", "-inform", "DER", "-outform", "PEM", input=der).stdout
                    (d/f"{key}.pem").write_bytes(pem_data)
                    certs[key] = {"sha256": sha(der), "image_offsets": offsets}
                pem = d/f"{key}.pem"
                need(verify(sig, body, pem), "detached signature verification failed")
                if not controls or member.endswith("/bluetooth.ko"):
                    mutated = bytes([payload[0] ^ 1]) + payload[1:]
                    body.write_bytes(mutated)
                    need(not verify(sig, body, pem), "mutated content unexpectedly verified")
                    controls.append(member)
                receipts[member] = {"sha256": expected, "signer_serial": key}
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                failures[member] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return {"embedded_certificates": certs, "module_receipts": receipts, "failures": failures,
            "bitflip_controls_rejected": controls,
            "candidate_cms_integrity_passed": not failures and len(receipts) == len(entries) and bool(controls),
            "device_trust_verified": False, "flashable": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("bundle", "evidence"):
        p.add_argument("--"+field, type=Path, required=True)
    for field in ("bundle-sha", "evidence-sha", "source", "control"):
        p.add_argument("--"+field, required=True)
    args = p.parse_args()
    C = runpy.run_path(str(Path(__file__).with_name("audit-preview01-gki-cohort.py")))
    get, check = C["A"]["get"], C["A"]["check_zip"]
    sha = C["sha"]
    try:
        with check(args.bundle, args.bundle_sha) as z, check(args.evidence, args.evidence_sha) as e:
            lock = get(z, "preview-source-lock.json")
            source = json.loads(lock)["source"]
            need(lock == get(e, "preview-source-lock.json") and
                 args.source == source["sha"] == get(e,"common.sha").decode().strip() and
                 source["tree"] == get(e,"common.tree").decode().strip() and
                 args.control == get(e,"control.sha").decode().strip(), "source/run mismatch")
            image = get(z, "Image")
            need(sha(image) == get(e, "Image.sha256").decode().split()[0] and
                 image[56:60] == b"ARM\x64", "Image hash or ARM64 header mismatch")
            manifest, _ = C["load_cohort"](z)
            need(get(z,"gki-cohort/inventory.json") == get(e,"preview-gki-cohort.json"),
                 "cohort inventory mismatch")
            result = audit(z, image, manifest, sha)
            result.update(source=args.source, control=args.control, image_sha256=sha(image),
                          bundle_sha256=args.bundle_sha, evidence_sha256=args.evidence_sha)
    except (ValueError, OSError, KeyError, IndexError, TypeError, EOFError, zipfile.BadZipFile) as exc:
        p.exit(2, f"Rejected signature evidence: {exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(not result["candidate_cms_integrity_passed"])


if __name__ == "__main__":
    raise SystemExit(main())
