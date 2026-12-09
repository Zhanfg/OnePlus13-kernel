import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    "bolt_evidence", Path(__file__).with_name("hash-bolt-kernel-sections.py")
)
BOLT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BOLT)


class CertificateControlEvidenceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        config = "CONFIG_MODULE_SIG=y\nCONFIG_MODULE_SIG_ALL=y\n"
        for i, n in enumerate(("fresh-key-1", "fixed-key", "fresh-key-2")):
            digest = ("1" if i < 2 else "2") * 64
            (self.base / f"{n}-image.sha256").write_text(digest + "  Image\n")
            (self.base / f"{n}-public-cert.sha256").write_text(digest + "\n")
            (self.base / f"{n}-input-public-cert.sha256").write_text(digest + "\n")
            (self.base / f"{n}-image.config").write_text(config)
            (self.base / f"{n}.symvers").write_text("0x01234567\ttest_export\tvmlinux\n")
            (self.base / f"{n}-sections.json").write_text(json.dumps({
                name: {"size": 64, "address": 128, "sha256": "a" * 64}
                for name in BOLT.REQUIRED
            }))

    def test_valid_three_trial_control(self):
        result = BOLT.compare(self.base)
        self.assertTrue(result["same_key_image_identical"])
        self.assertFalse(result["fresh_key_image_identical"])
        self.assertEqual(result["symvers_rows"], 1)

    def test_reject_mismatched_signing_inputs(self):
        (self.base / "fixed-key-input-public-cert.sha256").write_text("2" * 64)
        with self.assertRaisesRegex(ValueError, "certificate controls"):
            BOLT.compare(self.base)

    def test_require_signing(self):
        (self.base / "fixed-key-image.config").write_text("CONFIG_MODULE_SIG=y\n")
        with self.assertRaisesRegex(ValueError, "module signing"):
            BOLT.compare(self.base)

    def test_refuse_different_symbols(self):
        (self.base / "fixed-key.symvers").write_text("0x01234567\tdifferent_export\tvmlinux\n")
        with self.assertRaisesRegex(ValueError, "symbol evidence differs"):
            BOLT.compare(self.base)

    def test_refuse_missing_sections(self):
        (self.base / "fixed-key-sections.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "ELF section evidence"):
            BOLT.compare(self.base)

    def test_refuse_malformed_hash(self):
        (self.base / "fixed-key-image.sha256").write_text("notsha  Image")
        with self.assertRaisesRegex(ValueError, "SHA-256 evidence"):
            BOLT.compare(self.base)


if __name__ == "__main__":
    unittest.main()
