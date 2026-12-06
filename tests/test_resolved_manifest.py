"""Regression cases for pinned-versus-resolved Android Repo manifests."""
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify-resolved-manifest.py"
PIN = "1" * 40


def project(path, sha=PIN):
    return f'<project name="vendor" path="{path}" revision="{sha}" />'


class ResolvedManifestTests(unittest.TestCase):
    def run_gate(self, expected, resolved):
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory) / f"{i}.xml" for i in range(2)]
            for path, entries in zip(paths, [expected, resolved]):
                path.write_text(f"<manifest>{entries}</manifest>")
            return subprocess.run(["python3", SCRIPT, *paths], capture_output=True, text=True)

    def test_repo_root_alias_is_equivalent(self):
        run = self.run_gate(project("./"), project("."))
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_nonroot_path_change_is_rejected(self):
        run = self.run_gate(project("vendor"), project("vendor-alt"))
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("missing:", run.stderr)

    def test_sha_drift_is_rejected(self):
        run = self.run_gate(project("./"), project(".", "2" * 40))
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("wrong SHA:", run.stderr)

    def test_duplicate_normalized_identity_is_rejected(self):
        run = self.run_gate(project("./"), project(".") + project("./"))
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("duplicate project identity", run.stderr)
