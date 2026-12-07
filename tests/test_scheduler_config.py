import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/audit-scheduler-config.py"
H = "CONFIG_HMBIRD_SCHED"
S = "CONFIG_SCHED_CLASS_EXT"


class SchedulerConfig(unittest.TestCase):
    def run_case(self, text, *flags):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "final.config"
            f.write_text(text)
            p = subprocess.run(["python3", SCRIPT, f, *flags], capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout) if p.stdout else None

    def test_missing_other_selector_is_not_disabled(self):
        status, report = self.run_case(f"{H}=y\n", "--expect", "hmbird")
        self.assertEqual(status, 0)
        self.assertTrue(report["expected_match"])
        self.assertIsNone(report["selectors"]["sched_ext"]["value"])
        for k in ("runtime_verified", "source_pairing_verified", "kmi_verified"):
            self.assertFalse(report[k])

    def test_explicit_unset_is_retained(self):
        status, report = self.run_case(f"{S}=y\n# {H} is not set\n")
        self.assertEqual(status, 0)
        self.assertEqual(report["selectors"]["hmbird"]["value"], "n")

    def test_expected_mismatch(self):
        status, report = self.run_case(f"{S}=y\n", "--expect", "hmbird")
        self.assertEqual(status, 1)
        self.assertFalse(report["expected_match"])

    def test_both_selected_is_not_a_single_profile(self):
        status, report = self.run_case(f"{H}=y\n{S}=y\n")
        self.assertEqual(status, 1)
        self.assertEqual(report["observation"], "both-selected")

    def test_explicitly_none_and_unknown_are_distinct(self):
        for text, expected in [(f"{H}=n\n{S}=n\n", "none-selected"), (f"{H}=n\n", "undetermined")]:
            with self.subTest(expected=expected):
                status, report = self.run_case(text)
                self.assertEqual(status, 2)
                self.assertEqual(report["observation"], expected)

    def test_invalid_checks_are_not_a_positive_result(self):
        for text in [f"{H}=y\n{H}=n\n", f"{S}=m\n", f"{H}=y\n {S}=y\n", "x" * (1024 * 1024 + 1)]:
            with self.subTest(length=len(text)):
                self.assertEqual(self.run_case(text), (2, None))
