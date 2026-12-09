# SPDX-License-Identifier: GPL-2.0-only
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/charon-mem-verify.py"
SPEC = importlib.util.spec_from_file_location("charon_mem_verify", SCRIPT)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

DATA = b"CHARON_MEM_VERIFY_DATA compressor=lz4 original=131072 payload=35000 allocated=41000 same=8"
SHUTDOWN = b"reboot: Power down"


class VerifyTest(unittest.TestCase):
    def test_real_serial_shape(self):
        log = b"\r\n".join((DATA, MOD.PASS, SHUTDOWN))
        self.assertEqual(MOD.verify_serial(log, "lz4")["same_pages"], 8)
        for invalid in (DATA, DATA + b"\n" + MOD.PASS,
                        log + b"\nCHARON_MEM_VERIFY_FAIL", log + b"\n" + MOD.PASS,
                        log.replace(b"same=8", b"same=0"),
                        log.replace(b"original=131072", b"original=65536")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                MOD.verify_serial(invalid, "lz4")
        with self.assertRaises(ValueError):
            MOD.verify_serial(log, "lz4kd")

    def test_input_lock_rejects_mismatch_and_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image, lock = root / "Image", root / "pins.json"
            image.write_bytes(b"kernel")
            lock.write_text(json.dumps({"Image": MOD.sha256(b"kernel")}))
            self.assertEqual(MOD.locked_inputs(root, lock), {"Image": b"kernel"})
            image.write_bytes(b"other")
            with self.assertRaises(ValueError):
                MOD.locked_inputs(root, lock)
            lock.write_text(json.dumps({"Image": MOD.sha256(b"other"), "../module": "0" * 64}))
            with self.assertRaises(ValueError):
                MOD.locked_inputs(root, lock)
            image.unlink()
            image.symlink_to(lock)
            lock.write_text(json.dumps({"Image": "0" * 64}))
            with self.assertRaises(OSError):
                MOD.locked_inputs(root, lock)
            image.unlink()
            os.mkfifo(image)
            with self.assertRaises(ValueError):
                MOD.locked_inputs(root, lock)

    def test_qemu_constraints(self):
        cmd = MOD.qemu_command("Image", "initramfs", None)
        self.assertIn("virt,accel=tcg", cmd)
        self.assertIn("-nodefaults", cmd)
        self.assertEqual(cmd[cmd.index("-nic") + 1], "none")
        for opt in ("-drive", "-blockdev", "-hda", "-device", "-fsdev", "-virtfs",
                    "-netdev", "-enable-kvm", "-qmp"):
            self.assertNotIn(opt, cmd)

    def test_initramfs_contains_only_expected_entries(self):
        out = io.BytesIO()
        MOD.make_initramfs(out, b"guest-binary", {"Image": b"no", "zram.ko": b"module"})
        data, cursor, contents = out.getvalue(), 0, {}
        while cursor < len(data):
            self.assertEqual(data[cursor:cursor+6], b"070701")
            values = [int(data[i:i+8], 16) for i in range(cursor+6, cursor+110, 8)]
            end_name = cursor + 110 + values[11]
            name = data[cursor+110:end_name-1].decode()
            body = (end_name + 3) & ~3
            contents[name] = (values, data[body:body+values[6]])
            cursor = (body + values[6] + 3) & ~3
        self.assertEqual(set(contents), {"dev", "dev/console", "proc", "sys", "init",
                                          "charon-mem-verify.initramfs", "zram.ko", "TRAILER!!!"})
        self.assertEqual(contents["init"][1], b"guest-binary")
        self.assertEqual(contents["dev/console"][0][9:11], [5, 1])


if __name__ == "__main__":
    unittest.main()
