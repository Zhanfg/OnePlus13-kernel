"""The diagnostic is opt-in and must reject unrelated Git checkouts."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
APPLY = ROOT / "scripts/apply-oem-hibernate-control.sh"


class HibernationControlTest(unittest.TestCase):
    def test_profile_is_not_default_and_uses_official_recipe(self):
        workflow = (ROOT / ".github/workflows/oem-container.yml").read_text()
        script = (ROOT / "scripts/build-oem-container.sh").read_text()
        self.assertIn("          - official-hibernate-control\n", workflow)
        self.assertIn("        default: candidate\n", workflow)
        self.assertIn("official-control|official-hibernate-control|official-dma-control|"
                      "official-hibernate-dma-control)\n"
                      "    manifest=manifests/oem-official-control-pinned.xml", script)
        self.assertIn('if (( hibernate )); then\n'
                      '  bash "$root/scripts/apply-oem-hibernate-control.sh"', script)

    def test_tracked_patches_match_helper_digests(self):
        helper = APPLY.read_text()
        patches = sorted((ROOT / "patches").glob("oem-hibernate-*.patch"))
        self.assertEqual(len(patches), 2)
        for patch in patches:
            with self.subTest(patch=patch.name):
                self.assertIn(patch.name, helper)
                self.assertIn(hashlib.sha256(patch.read_bytes()).hexdigest(), helper)

    def test_unknown_common_pin_stops_before_writing_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            subprocess.run(["git", "init", "-q", d], check=True)
            subprocess.run(["git", "-C", d, "-c", "user.name=Test", "-c",
                            "user.email=test@example.invalid", "commit",
                            "--allow-empty", "-qm", "unrecognized fixture"], check=True)
            evidence = root / "evidence"
            result = subprocess.run(["bash", APPLY, root, root, evidence],
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("common pin mismatch", result.stderr)
            self.assertFalse(evidence.exists())
