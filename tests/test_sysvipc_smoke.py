from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("sysvipc-smoke.c")


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("cc"),
                     "Linux and a C compiler required")
class SysvipcSmoke(unittest.TestCase):
    def test_private_object_lifetimes(self):
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "sysvipc-smoke"
            compile_result = subprocess.run(
                ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", SCRIPT, "-o", binary],
                capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(compile_result.returncode, 0, compile_result.stderr)
            run = subprocess.run([binary], capture_output=True, text=True, timeout=10)
            if run.returncode == 77:
                self.skipTest(run.stderr.strip())
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("PASS: SEM_UNDO, CLONE_SYSVSEM and IPC_RMID", run.stdout)
