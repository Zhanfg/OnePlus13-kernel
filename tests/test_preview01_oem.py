#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("preview_audit", Path(__file__).resolve().parents[1] / "scripts" / "audit-preview01-oem.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class ScreeningTests(unittest.TestCase):
    def test_fails_on_changed_crc_and_unexpected_provider(self):
        old = audit.kmi.parse_symvers(b"0x12345678\tfoo\tvmlinux\tEXPORT_SYMBOL\t\n")
        new = audit.kmi.parse_symvers(
            b"0x12345679\tfoo\tvmlinux\tEXPORT_SYMBOL\t\n"
            b"0x11111111\tbar\tvmlinux\tEXPORT_SYMBOL_GPL\t\n"
            b"0x22222222\tbaz\tnet/sched/sch_pie\tEXPORT_SYMBOL_GPL\t\n")
        issues, additions, unexpected = audit.compare(old, new)
        self.assertEqual([row["problem"] for row in issues], ["crc_changed"])
        self.assertEqual(set(additions), {"bar", "baz"})
        self.assertEqual(unexpected, ["bar"])

    def test_trailer_is_structural_only(self):
        sig = b"fake"  # The parser checks layout; it is not a trust verifier.
        trailer = b"\x00\x00\x02" + bytes(5) + len(sig).to_bytes(4, "big")
        self.assertTrue(audit.module_trailer(b"elf" + sig + trailer + audit.MARKER))
        self.assertFalse(audit.module_trailer(b"elf" + sig + bytes(12) + audit.MARKER))
        self.assertFalse(audit.module_trailer(b"elf" + sig))

    def test_digest_is_checked_before_members(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "e.zip"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("Module.symvers", b"data")
            with self.assertRaisesRegex(ValueError, "artifact SHA-256 mismatch"):
                audit.check_zip(path, "0" * 64)
            with audit.check_zip(path, audit.digest(path.read_bytes())) as z:
                self.assertEqual(audit.get(z, "Module.symvers"), b"data")
                with self.assertRaisesRegex(ValueError, "missing"):
                    audit.get(z, "Image")
