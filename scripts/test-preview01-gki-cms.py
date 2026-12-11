#!/usr/bin/env python3
"""Host-only tests for the detached CMS audit; keys are ephemeral fixtures."""
import hashlib
from io import BytesIO
from pathlib import Path
import runpy
import tempfile
import unittest
import zipfile

M = runpy.run_path(str(Path(__file__).with_name("audit-preview01-gki-cms.py")))
SHA = lambda data: hashlib.sha256(data).hexdigest()
S = 0x123412341234123412
BODY = b"\x7fELF test payload \x00\xff"


def module(sig, data=BODY):
    return data + sig + b"\0\0\x02\0\0\0\0\0" + len(sig).to_bytes(4,"big") + M["MARK"]


class TestCMS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        d = Path(temp.name)
        cls.d = d
        (d/"body").write_bytes(BODY)
        for name in ("one", "two"):
            M["openssl"]("req", "-new", "-x509", "-newkey", "rsa:2048", "-nodes",
                         "-subj", "/CN=Fixture "+name, "-days", "1", "-set_serial", hex(S),
                         "-keyout", d/(name+".key"), "-out", d/(name+".pem"))
        cls.cert = {k:M["openssl"]("x509", "-in", d/(k+".pem"), "-outform", "DER").stdout
                    for k in ("one", "two")}
        cls.detached = cls.sign()
        cls.image = b"untrusted padding" + cls.cert["one"] + bytes(400)

    @classmethod
    def sign(cls, *opts):
        d = cls.d
        return M["openssl"]("cms", "-sign", "-binary", "-noattr", "-nocerts",
                            "-signer", d/"one.pem", "-inkey", d/"one.key",
                            "-outform", "DER", "-in", d/"body", *opts).stdout

    def audit(self, actual, image=None):
        arc = BytesIO()
        with zipfile.ZipFile(arc,"w") as z:
            z.writestr("gki-cohort/modules/bluetooth.ko",actual)
        with zipfile.ZipFile(arc) as z:
            return M["audit"](z, self.image if image is None else image,
                              {"modules":{"bluetooth.ko":{"sha256":SHA(actual)}}}, SHA)

    def test_candidate_signer_and_negative_control(self):
        result = self.audit(module(self.detached))
        self.assertTrue(result["candidate_cms_integrity_passed"], result)
        self.assertFalse(result["device_trust_verified"])
        self.assertEqual(result["bitflip_controls_rejected"], ["gki-cohort/modules/bluetooth.ko"])

    def test_bad_mutated_payload(self):
        result = self.audit(module(self.detached, BODY+b"corrupt"))
        self.assertIn("detached signature verification failed", str(result["failures"]))

    def test_wrong_cert_at_same_serial(self):
        self.assertFalse(self.audit(module(self.detached),self.cert["two"])["candidate_cms_integrity_passed"])

    def test_no_cert_or_ambiguous_cert(self):
        for image in (b"no certificate", self.image+self.cert["two"]):
            self.assertIn("missing or ambiguous",str(self.audit(module(self.detached),image)["failures"]))

    def test_attached_content_not_accepted(self):
        result = self.audit(module(self.sign("-nodetach")))
        self.assertIn("expected detached CMS",str(result["failures"]))

    def test_zero_length_signature(self):
        self.assertIn("invalid module signature trailer", str(self.audit(module(b""))["failures"]))


if __name__ == "__main__":
    unittest.main()
