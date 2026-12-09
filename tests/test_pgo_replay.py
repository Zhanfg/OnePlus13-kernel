import pathlib
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "build-pgo-118.sh"


class PgoReplayTests(unittest.TestCase):
    def test_unsupported_mode_is_rejected_before_preparation(self):
        result = subprocess.run(["bash", SCRIPT, "unknown"], capture_output=True)
        self.assertEqual(result.returncode, 2)

    def test_unpinned_compiler_archive_stops_before_preparation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            (root / "scripts").mkdir()
            copied = root / "scripts" / SCRIPT.name
            shutil.copyfile(SCRIPT, copied)
            (root / "pgo-replay").mkdir()
            (root / "pgo-replay" / "clang-lld-pgo.tar.zst").write_bytes(b"wrong bytes")
            # A nonexistent prepare-fast script makes accidental preparation distinguishable.
            result = subprocess.run(["bash", copied, "replay-18"], capture_output=True)
            self.assertEqual(result.returncode, 1)
            stage, code, _ = (root / "pgo-evidence" / "exit.tsv").read_text().strip().split("\t")
            self.assertEqual((stage, code), ("replay-artifact", "1"))
            self.assertFalse((root / "pgo-work" / "replay-compiler").exists())
