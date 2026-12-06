import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class DiskGuard(unittest.TestCase):
    def run_guard(self, reserve, command):
        with tempfile.TemporaryDirectory() as d:
            evidence = pathlib.Path(d)
            run = subprocess.run([sys.executable, str(ROOT / 'scripts/disk-guard.py'),
                '--reserve-gib', str(reserve), '--interval', '.01',
                '--evidence', d, '--', sys.executable, '-c', command],
                capture_output=True, text=True)
            self.assertTrue((evidence / 'disk.log').exists())
            return run, (evidence / 'disk-blocked.txt').exists()

    def test_child_failure_propagates(self):
        run, blocked = self.run_guard(0, 'raise SystemExit(17)')
        self.assertEqual(run.returncode, 17)
        self.assertFalse(blocked)

    def test_insufficient_space_blocks_start(self):
        run, blocked = self.run_guard(999999, 'print("CHILD_STARTED")')
        self.assertEqual(run.returncode, 75)
        self.assertTrue(blocked)
        self.assertNotIn('CHILD_STARTED', run.stdout)
