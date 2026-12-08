import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class GenksymsEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scheduler = self.root / "kernel/sched/core.symtypes"
        self.module = self.root / "kernel/module/version.symtypes"
        for p in (self.scheduler, self.module):
            p.parent.mkdir(parents=True)
        self.scheduler.write_text(
            "wake_up_process int wake_up_process ( s#task_struct * )\n"
            "s#task_struct struct task_struct { s#sysv_shm sysvshm ; }\n"
        )
        self.module.write_text(
            "module_layout void module_layout ( s#module * )\n"
            "s#module struct module { s#tracepoint * p ; }\n"
            "s#tracepoint struct tracepoint { s#module * owner ; }\n"
        )

    def cli(self):
        return subprocess.run([sys.executable, ROOT / "scripts/summarize-genksyms.py", self.root],
                              capture_output=True, text=True)

    def test_export_reference_and_optional_task_through_cycle(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)["files"]
        wake = report["kernel/sched/core.symtypes"]
        mod = report["kernel/module/version.symtypes"]
        self.assertEqual(wake["type_reference_path"], ["wake_up_process", "s#task_struct"])
        self.assertTrue(wake["task_struct_mentions_sysvshm"])
        self.assertIsNone(mod["type_reference_path"])
        self.assertNotIn("struct task_struct {", result.stdout)

    def test_transitive_reference_and_members_absent(self):
        with self.module.open("a") as f:
            f.write("s#tracepoint_func struct tracepoint_func { s#task_struct * p ; }\n"
                    "s#task_struct struct task_struct { int pid ; }\n")
        self.module.write_text(self.module.read_text().replace("s#module * owner", "s#tracepoint_func * f"))
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        mod = json.loads(result.stdout)["files"]["kernel/module/version.symtypes"]
        self.assertEqual(mod["type_reference_path"], ["module_layout", "s#module", "s#tracepoint",
                                                     "s#tracepoint_func", "s#task_struct"])
        self.assertFalse(mod["task_struct_mentions_sysvshm"])

    def test_missing_or_duplicate_expected_types_fail(self):
        self.scheduler.write_text("wake_up_process int wake_up_process ( void )\n")
        self.assertEqual(self.cli().returncode, 2)
        with self.scheduler.open("a") as f:
            f.write("wake_up_process int wake_up_process ( void )\n")
        self.assertIn("duplicate type entry", self.cli().stderr)

    def test_dispatch_default_remains_off_and_profile_scope_is_narrow(self):
        workflow = (ROOT / ".github/workflows/oem-container.yml").read_text()
        runner = (ROOT / "scripts/build-oem-container.sh").read_text()
        self.assertIn("        type: boolean\n        default: false\n", workflow)
        self.assertIn("0:*|1:prefeature-kmi-control|1:sysvipc-only-kmi-control|1:sysvipc-task-storage)", runner)
        self.assertIn('test "$(cat "$e/kmi-symtypes-requested.txt")" = "$symtypes"', runner)
