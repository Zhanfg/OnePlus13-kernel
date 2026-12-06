import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


COMPARATOR = Path(__file__).resolve().parents[1] / "scripts/compare-kmi-symbols.py"


class TestKmiSymbolDiff(unittest.TestCase):
    def invoke(self, old, new, required):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / n for n in ("reference", "candidate", "required")]
            for path, text in zip(paths, (old, new, required)):
                path.write_bytes(text.encode("utf-8"))
            return subprocess.run(
                [sys.executable, COMPARATOR, "--reference", paths[0],
                 "--candidate", paths[1], "--required", paths[2]],
                capture_output=True, text=True, check=False,
            )

    def test_only_required_symbols_are_compared(self):
        old = "0x00000001\tstable\tvmlinux\tEXPORT_SYMBOL\t\n"
        new = (old.rstrip("\t\n") + "\n"
               + "0x00000002\textra\tvmlinux\tEXPORT_SYMBOL_GPL\tPRIVATE\n")
        result = self.invoke(old, new, "# input\nstable\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["matched"])
        self.assertFalse(report["kmi_verified"])
        self.assertEqual(report["sha256"]["reference"], hashlib.sha256(old.encode()).hexdigest())

    def test_detects_metadata_changes_zero_crc_and_absence(self):
        old = (
            "0x00000001\tchanged\tvmlinux\tEXPORT_SYMBOL\tOLD\n"
            "0x00000000\tzero_crc\tvmlinux\tEXPORT_SYMBOL\t\n"
            "0x00000002\tmissing\tvmlinux\tEXPORT_SYMBOL\t\n"
        )
        new = (
            "0x00000002\tchanged\tdrivers/sample\tEXPORT_SYMBOL_GPL\tNEW\n"
            "0x00000000\tzero_crc\tvmlinux\tEXPORT_SYMBOL\t\n"
        )
        result = self.invoke(old, new, "zero_crc\nmissing\nchanged\nabsent_both\n")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(
            [n["problem"] for n in report["differences"]],
            ["missing", "crc_changed", "owner_changed", "export_changed",
             "namespace_changed", "missing", "unverified_crc"],
        )
        self.assertFalse(report["matched"])
        self.assertEqual(report["differences"][0]["inputs"], ["reference", "candidate"])

    def test_missing_or_ambiguous_inputs_fail_closed(self):
        valid = "0x00000001\tstable\tvmlinux\tEXPORT_SYMBOL\t\n"
        for old, new, required in [
            (valid, valid * 2, "stable\n"),
            (valid, "", "stable\n"),
            (valid, valid, "# no required exports\n"),
            (valid, valid, "stable\nstable\n"),
            (valid, "not a symvers row\n", "stable\n"),
        ]:
            with self.subTest(old=old, new=new, required=required):
                result = self.invoke(old, new, required)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
