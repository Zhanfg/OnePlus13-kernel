import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts/compare-build-evidence.py"


class BuildEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.left, self.right = (pathlib.Path(tmp.name) / name for name in ("a", "b"))
        for side in (self.left, self.right):
            side.mkdir()
            for name, value in {
                "control.sha": "a" * 40,
                "sync.ok": "a" * 40,
                "build-profile.txt": "candidate-common",
                "common-build-target.txt": "//common:kernel_aarch64",
                "final.config": "CONFIG_ARM64_4K_PAGES=y",
                "resolved.xml": "<manifest/>",
                "Image.sha256": "a" * 64 + f"  {side}/Image",
            }.items():
                (side / name).write_text(value + "\n", encoding="utf-8")
            self.symbols(side, "vmlinux.symvers")

    def symbols(self, side, name):
        data = b"0x12345678\tsymbol\tvmlinux\tEXPORT_SYMBOL\t\n"
        (side / name).write_bytes(data)
        (side / (name + ".sha256")).write_text(
            f"{hashlib.sha256(data).hexdigest()}  {name}\n", encoding="utf-8")

    def run_tool(self):
        return subprocess.run([sys.executable, SCRIPT, self.left, self.right],
                              capture_output=True, text=True, check=False)

    def test_matching_report_and_missing_aggregate(self):
        self.symbols(self.right, "Module.symvers")
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)["comparisons"]
        self.assertEqual(rows["reported_image_sha256"]["result"], "match")
        self.assertEqual(rows["Module.symvers"]["result"], "not_comparable")

    def test_changed_control_and_reported_image_are_visible(self):
        for name in ("control.sha", "sync.ok"):
            (self.right / name).write_text("b" * 40 + "\n")
        (self.right / "Image.sha256").write_text("b" * 64 + "  /runner/Image\n")
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        rows = json.loads(result.stdout)["comparisons"]
        self.assertEqual(rows["control.sha"]["result"], "different")
        self.assertEqual(rows["reported_image_sha256"]["result"], "different")
        self.assertEqual(rows["final.config"]["result"], "match")

    def test_corrupt_table_is_an_input_failure(self):
        (self.right / "vmlinux.symvers").write_text("altered\n")
        result = self.run_tool()
        self.assertEqual(result.returncode, 2)
        self.assertIn("checksum mismatch", result.stderr)

    def test_checksum_without_optional_table_is_not_absence(self):
        self.symbols(self.right, "Module.symvers")
        (self.right / "Module.symvers").unlink()
        result = self.run_tool()
        self.assertEqual(result.returncode, 2)
        self.assertIn("expected a regular evidence file", result.stderr)

    def test_reported_image_filename_must_match(self):
        (self.right / "Image.sha256").write_text("a" * 64 + "  /runner/boot.img\n")
        result = self.run_tool()
        self.assertEqual(result.returncode, 2)
        self.assertIn("wrong target", result.stderr)

    def test_unpaired_sync_is_an_input_failure(self):
        (self.right / "sync.ok").write_text("b" * 40 + "\n")
        result = self.run_tool()
        self.assertEqual(result.returncode, 2)
        self.assertIn("sync and control commits disagree", result.stderr)

    def elf_report(self, side, *, changed=False, removed=False, invalid=False):
        sections = dict.fromkeys((
            ".text", ".rodata", ".notes", ".init.text", ".init.rodata",
            ".data", ".BTF", ".note.gnu.build-id",
        ))
        for name in (".text", ".rodata", ".data"):
            sections[name] = {"bytes": 6, "sha256": "a" * 64}
        if changed:
            sections[".rodata"]["sha256"] = "b" * 64
        if removed:
            sections[".data"] = None
        if invalid:
            sections[".text"]["bytes"] = True
        (side / "vmlinux-sections.json").write_text(json.dumps({
            "schema_version": 1, "sections": sections
        }))

    def test_reported_elf_section_changes_and_disappearance(self):
        self.elf_report(self.left)
        self.elf_report(self.right, changed=True, removed=True)
        result = self.run_tool()
        self.assertEqual(result.returncode, 1, result.stderr)
        rows = json.loads(result.stdout)["reported_elf_sections"]
        self.assertEqual(rows[".text"]["result"], "match")
        self.assertEqual(rows[".rodata"]["result"], "different")
        self.assertEqual(rows[".data"]["result"], "different")
        self.assertEqual(rows[".notes"]["result"], "not_comparable")

    def test_old_archive_does_not_turn_absent_elf_evidence_into_drift(self):
        self.elf_report(self.right)
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)["reported_elf_sections"]
        self.assertTrue(all(row["result"] == "not_comparable" for row in rows.values()))

    def test_invalid_elf_section_report_fails_closed(self):
        self.elf_report(self.right, invalid=True)
        result = self.run_tool()
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid section record", result.stderr)
        self.assertFalse(result.stdout)

    def test_duplicate_elf_fields_fail_closed(self):
        (self.left / "vmlinux-sections.json").write_text(
            '{"schema_version":1,"schema_version":1,"sections":{}}')
        result = self.run_tool()
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate JSON key", result.stderr)
