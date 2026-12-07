import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "hash-elf-sections.py"
spec = importlib.util.spec_from_file_location("section_digest", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ElfEvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.binary = self.root / "fixture"
        self.binary.write_bytes(b"abcdef012345")
        self.text = "  [ 1] .text PROGBITS 00000004 000000 000006 00 AX 0 0 1\n"
        self.rodata = "  [ 2] .rodata PROGBITS 00000004 000006 000006 00 A 0 0 1\n"

    def test_expected_digest_only(self):
        result = module.summarize(self.binary, self.text + self.rodata)
        self.assertEqual(result[".text"], {
            "bytes": 6, "sha256": hashlib.sha256(b"abcdef").hexdigest()
        })
        self.assertIsNone(result[".notes"])

    def test_duplicate_sections_fail(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            module.summarize(self.binary, self.text + self.rodata + self.text)

    def test_out_of_bounds_fails(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            module.summarize(self.binary, self.text + self.rodata.replace("000006 000006", "000006 000007"))

    def test_missing_required_section_fails(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            module.summarize(self.binary, self.text)

    def test_cli_real_elf(self):
        src = self.root / "fixture.c"
        src.write_text('const char marker[] = "section diagnostic fixture";\n'
                       'int main(void) { return marker[0]; }\n')
        subprocess.run(["cc", str(src), "-o", str(self.binary)], check=True)
        result = subprocess.run([sys.executable, SCRIPT, self.binary],
                                check=True, text=True, capture_output=True)
        report = json.loads(result.stdout)
        self.assertNotIn("section diagnostic fixture", result.stdout)
        self.assertGreater(report["sections"][".text"]["bytes"], 0)
        self.assertGreater(report["sections"][".rodata"]["bytes"], 0)
