import importlib.util
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "compare_memory", ROOT / "scripts/compare-memory-118-debug.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CompareMemoryDebug(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.old, self.new = root / "old", root / "new"
        for i, (p, profile) in enumerate(((self.old, "stock"), (self.new, "memory-lz4"))):
            p.mkdir()
            values = dict(MODULE.REQUIRED)
            values.update({k: v[i] for k, v in MODULE.EXPECTED_DELTA.items()})
            configs = "".join((f"# {k} is not set" if v == "n" else f"{k}={v}") + "\n"
                              for k, v in values.items())
            files = {
                "image.config": configs, "final.config": configs,
                "profile.txt": profile, "mode.txt": "debug", "exit.tsv": "complete\t0\t42",
                "common.sha": "a"*40, "control.sha": str(i)*40,
                "compiler.sha256": "b"*64+"  /different/host/clang\n"+"c"*64+"  /tmp/ld.lld\n",
                "Module.symvers": "0x00123456\tsymbol\tvmlinux\tEXPORT_SYMBOL\t\n",
                "modules.order": "drivers/memory/example.o\n", "modules.builtin": "foo.ko\n",
            }
            for name, contents in files.items():
                (p / name).write_text(contents)

    def test_expected_config_and_evidence_report_different_control_pins(self):
        report = MODULE.compare(self.old, self.new)
        self.assertEqual(report["result"], "expected")
        self.assertFalse(report["same_control"])
        self.assertEqual(report["export_rows"], [1, 1])

    def test_rejects_drifts_that_look_like_a_build_pass(self):
        for name in ("image.config", "final.config"):
            f = self.new / name
            f.write_text(f.read_text() + "CONFIG_EXTRA_OPTION=y\n")
        (self.new / "Module.symvers").write_text("0xf1234567\tsymbol2\tvmlinux\tEXPORT_SYMBOL\t\n")
        report = MODULE.compare(self.old, self.new)
        self.assertEqual(report["result"], "differs")
        self.assertFalse(report["checks"]["only_expected_config_delta"])
        self.assertFalse(report["checks"]["exports_equal"])

    def test_incomplete_evidence_fails_closed(self):
        (self.new / "exit.tsv").write_text("compile\t1\t42\n")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            MODULE.compare(self.old, self.new)
