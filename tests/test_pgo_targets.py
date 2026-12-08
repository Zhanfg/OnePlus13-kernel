import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
TARGETS = (
    "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu",
    "thumbv8a-unknown-linux-gnueabi",
)


class PgoTargetTests(unittest.TestCase):
    def test_probe_compiles_for_all_targets_and_rejects_missing_thumb(self):
        with tempfile.TemporaryDirectory() as directory:
            compiler = Path(directory, "clang")
            compiler.write_text(
                '#!/bin/bash\nset -eu\n'
                'grep -qx "int charon_target_probe(void) { return 1; }"\n'
                '[[ "$2 $3 $4 $5 $6 $7 $8" == "-ffreestanding -x c -c -o /dev/null -" ]]\n'
                'echo "$1"\n[[ "$1" != "--target=${REJECT_TARGET:-}" ]]\n'
            )
            compiler.chmod(0o755)
            cmd = ["bash", ROOT / "scripts/check-pgo-targets.sh", compiler]
            ok = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=10)
            self.assertEqual(
                [line for line in ok.stdout.splitlines() if line.startswith("--target=")],
                [f"--target={triple}" for triple in TARGETS],
            )
            no_thumb = subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                                      env={**os.environ, "REJECT_TARGET": TARGETS[-1]})
            self.assertNotEqual(no_thumb.returncode, 0)

    def test_both_compilers_use_the_same_backends_and_run_the_probe_before_use(self):
        script = (ROOT / "scripts/build-pgo-118.sh").read_text()
        self.assertIn("LLVM_TARGETS_TO_BUILD=ARM;AArch64;X86", script)
        for compiled, run in (("instrumented", "stage=train-kernel"),
                              ("optimized", "stage=paired-test")):
            probe = f'check-pgo-targets.sh" "$w/{compiled}/bin/clang"'
            self.assertLess(script.index(probe), script.index(run))
