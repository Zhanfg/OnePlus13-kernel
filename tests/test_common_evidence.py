import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build-candidate-common.sh"


class CommonEvidenceTest(unittest.TestCase):
    def run_build(self, files):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "tools").mkdir()
            evidence = root / "evidence"
            evidence.mkdir()
            for name in files:
                f = root / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("fixture\n")
            bazel = root / "tools/bazel"
            bazel.write_text(
                '#!/bin/bash\nset -eu\n'
                'test "$3" = --config=stamp\n'
                'test "$4" = --nozstd_dwarf_compression\n'
                'if [[ "$2" == build ]]; then test "$5" = //common:kernel_aarch64; exit; fi\n'
                'test "$2" = cquery && test "$5" = --output=files && test "$6" = //common:kernel_aarch64\n'
                'printf "%s" "$FAKE_OUTPUTS"\n'
            )
            bazel.chmod(0o755)
            run = subprocess.run(
                ["bash", SCRIPT, evidence, root / "cache"], cwd=root,
                env={**os.environ, "FAKE_OUTPUTS": "\n".join(files) + "\n"},
                capture_output=True, text=True, check=False,
            )
            return run, {p.name: p.read_text() for p in evidence.iterdir()}

    def test_copies_text_only_from_declared_outputs(self):
        run, evidence = self.run_build(["bazel-out/Image", "bazel-out/vmlinux.symvers"])
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(evidence["common-image.path"].endswith("/bazel-out/Image\n"))
        self.assertIn("vmlinux.symvers", evidence)
        self.assertIn("vmlinux.symvers.sha256", evidence)
        self.assertNotIn("Image", evidence)
        self.assertNotIn("Module.symvers", evidence)

    def test_ambiguous_or_missing_image_fails(self):
        for files in ([], ["a/Image", "b/Image"]):
            with self.subTest(files=files):
                run, evidence = self.run_build(files)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn("Expected one nonempty Image", run.stderr)
                self.assertNotIn("Image", evidence)

    def test_oem_qualified_aggregate_keeps_provenance(self):
        run, evidence = self.run_build([
            "bazel-out/Image", "bazel-out/kernel_aarch64_Module.symvers",
            "bazel-out/vmlinux.symvers",
        ])
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(evidence["Module.symvers"], "fixture\n")
        self.assertEqual(evidence["Module.symvers.source"], "kernel_aarch64_Module.symvers\n")
        self.assertIn("Module.symvers.sha256", evidence)
        self.assertIn("vmlinux.symvers", evidence)

    def test_aggregate_names_cannot_conflict(self):
        run, evidence = self.run_build([
            "bazel-out/Image", "a/Module.symvers", "b/kernel_aarch64_Module.symvers",
        ])
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Ambiguous aggregate", run.stderr)
        self.assertNotIn("Module.symvers", evidence)
