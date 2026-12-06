import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit-module-imports.py"
EXPORTS = (
    "0x00000001\tmatch\tvmlinux\tEXPORT_SYMBOL\t\n"
    "0x00000002\tchanged\tvmlinux\tEXPORT_SYMBOL_GPL\t\n"
    "0x00000000\tzero\tvmlinux\tEXPORT_SYMBOL\t\n"
)


class TestModuleImports(unittest.TestCase):
    def run_audit(self, files):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            exports = root / "Module.symvers"
            exports.write_text(EXPORTS)
            imports = []
            for name, content in files:
                p = root / name
                p.parent.mkdir(exist_ok=True, parents=True)
                p.write_text(content)
                imports.append(p)
            return subprocess.run(
                [sys.executable, SCRIPT, "--candidate", exports, "--imports", *imports],
                capture_output=True, text=True, check=False,
            )

    def test_match_is_not_full_kmi(self):
        p = self.run_audit([("radio.ko.versions", "0x00000001\tmatch\n")])
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads(p.stdout)
        self.assertTrue(report["matched"])
        self.assertFalse(report["kmi_verified"])
        self.assertEqual(report["modules"][0]["imports"], 1)

    def test_missing_changed_and_unverified_crc(self):
        p = self.run_audit([
            ("z.ko.versions", "0x00000003\tmiss\n0x00000001\tchanged\n0x00000000\tzero\n"),
            ("a.ko.versions", "0x00000001\tmatch\n"),
        ])
        self.assertEqual(p.returncode, 1, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual([m["name"] for m in report["modules"]], ["a.ko.versions", "z.ko.versions"])
        self.assertEqual(
            [d["problem"] for d in report["modules"][1]["differences"]],
            ["crc_changed", "not_in_candidate_export_table", "unverified_crc"],
        )

    def test_rejects_empty_malformed_or_ambiguous_evidence(self):
        good = "0x00000001\tmatch\n"
        for files in [
            [("a", "")], [("a", "not-a-crc symbol\n")], [("a", good * 2)],
            [("vendor/a", good), ("odm/a", good)],
        ]:
            with self.subTest(files=files):
                p = self.run_audit(files)
                self.assertEqual(p.returncode, 2)
                self.assertFalse(p.stdout)
