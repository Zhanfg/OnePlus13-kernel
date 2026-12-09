"""Fail-closed input checks for isolated queue smoke replay."""
import importlib.util
import pathlib
import tempfile
import unittest
from argparse import Namespace
from unittest import mock

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts/run-cake-qdisc-118.py"
SPEC = importlib.util.spec_from_file_location("qdisc_replay", SCRIPT)
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


class QdiscReplayTests(unittest.TestCase):
    def assert_invalid_input(self, builtins, make_inputs, message):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            make_inputs(root)
            out = root / "out"
            with mock.patch.object(RUNNER.subprocess, "run") as start:
                with self.assertRaisesRegex(ValueError, message):
                    RUNNER.run(Namespace(
                        input_dir=root, output_dir=out, builtins=builtins, qemu_firmware_dir=None,
                    ))
                start.assert_not_called()
            self.assertFalse(out.exists())

    def test_wrong_stock_or_cake_image_does_not_launch_guest(self):
        for builtins, name in [(True, "stock-Image"), (False, "Image")]:
            with self.subTest(builtins=builtins):
                self.assert_invalid_input(
                    builtins, lambda root: (root / name).write_bytes(b"wrong image"),
                    "Guest input digest rejected",
                )

    def test_symlink_is_not_a_guest_input(self):
        self.assert_invalid_input(
            True, lambda root: (root / "stock-Image").symlink_to("/dev/null"),
            "Expected regular guest input",
        )
