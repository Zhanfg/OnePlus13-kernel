import importlib.util
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("initramfs", ROOT / "scripts/sysvipc-guest-initramfs.py")
PACK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACK)


class GuestInitramfs(unittest.TestCase):
    def test_newc_contains_only_the_test_executables_and_ephemeral_console_nodes(self):
        blob = PACK.archive(b"init", b"smoke", b"ns")
        self.assertEqual(blob, PACK.archive(b"init", b"smoke", b"ns"))
        pos = 0
        records = {}
        while pos < len(blob):
            self.assertEqual(blob[pos:pos+6], b"070701")
            fields = [int(blob[start:start+8], 16) for start in range(pos+6, pos+110, 8)]
            _, mode, uid, gid, _, _, size, _, _, major, minor, namesize, _ = fields
            self.assertEqual((uid, gid), (0, 0))
            name = blob[pos+110:pos+110+namesize-1].decode("ascii")
            pos = (pos+110+namesize+3) & ~3
            data = blob[pos:pos+size]
            pos = (pos+size+3) & ~3
            records[name] = (mode, major, minor, data)
        self.assertEqual(set(records), {"dev", "dev/console", "dev/ttyAMA0", "init",
                                        "sysvipc-smoke", "proc", "sysvipc-namespace", "TRAILER!!!"})
        self.assertEqual(records["dev/console"], (stat.S_IFCHR | 0o600, 5, 1, b""))
        self.assertEqual(records["dev/ttyAMA0"], (stat.S_IFCHR | 0o600, 204, 64, b""))
        self.assertEqual(records["init"], (stat.S_IFREG | 0o755, 0, 0, b"init"))
        self.assertEqual(records["sysvipc-smoke"][-1], b"smoke")
        self.assertEqual(records["proc"], (stat.S_IFDIR | 0o555, 0, 0, b""))
        self.assertEqual(records["sysvipc-namespace"][-1], b"ns")

    @unittest.skipUnless(shutil.which("cc"), "host compiler required")
    def test_namespace_binary_refuses_host_invocation(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "sysvipc-namespace"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                            ROOT / "tests/sysvipc-namespace.c", "-o", target],
                           check=True, timeout=15)
            result = subprocess.run([target], capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 77, result)
            self.assertIn("disposable guest supervisor", result.stderr)

    def test_guest_is_explicit_opt_in_after_compile(self):
        workflow = (ROOT / ".github/workflows/oem-container.yml").read_text()
        build = (ROOT / "scripts/build-oem-container.sh").read_text()
        runner = (ROOT / "scripts/run-sysvipc-guest.sh").read_text()
        self.assertIn("      sysvipc_guest:\n", workflow)
        self.assertIn("0:*|1:sysvipc-only-kmi-control|1:sysvipc-task-storage)", build)
        self.assertLess(workflow.index("Build complete OEM source"),
                        workflow.index("Run SYSVIPC smoke and namespace tests in the isolated ARM64 guest"))
        self.assertIn("-nic none", runner)
        self.assertNotIn("-drive", runner)
        self.assertIn("result=pass child_exit=0", runner)
        self.assertIn("grep -Fxc 'PASS: IPC namespace", runner)

    def test_experimental_profile_alters_only_the_common_source_pin(self):
        import xml.etree.ElementTree as ET
        old_name = "oem-sysvipc-only-kmi-control-pinned.xml"
        new_name = "oem-sysvipc-task-storage-pinned.xml"
        old, new = [ET.parse(ROOT / "manifests" / key).getroot() for key in (old_name, new_name)]
        self.assertEqual(len(new.findall("project")), len(old.findall("project")))
        for parent in (old, new):
            common = parent.find("./project[@path='kernel_platform/common']")
            self.assertIsNotNone(common)
            self.assertEqual(common.get("name"), "Charon")
            common.attrib.pop("revision")
            common.attrib.pop("upstream")
        self.assertEqual(ET.tostring(old), ET.tostring(new))
        runner = (ROOT / "scripts/run-sysvipc-guest.sh").read_text()
        self.assertIn("modes=(off on)", runner)
        self.assertIn("android_arch_task_struct_size=64", runner)
        self.assertIn("vendor padding $padding", runner)
