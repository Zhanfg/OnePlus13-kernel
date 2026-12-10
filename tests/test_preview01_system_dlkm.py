import runpy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

M=runpy.run_path(str(Path(__file__).parents[1]/"scripts/collect-preview01-system-dlkm.py"))
ELF=b"\x7fELF\x02\x01"+bytes(10)+b"\x01\x00\xb7\x00"+bytes(44)
SIGNED=ELF+b"fixture-signature"+b"\x00\x00\x02"+bytes(5)+(17).to_bytes(4,"big")+b"~Module signature appended~\n"

@unittest.skipUnless(shutil.which("mke2fs") and shutil.which("debugfs"),"ext4 tools required")
class TestPreviewDlkm(unittest.TestCase):
    def replay(self, files):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            image=d/M["IMAGE"]
            payload=d/"tree"
            payload.mkdir()
            for name, body in files.items():
                path=payload/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(body)
            subprocess.run(["mke2fs","-t","ext4","-q","-d",str(payload),"-F",str(image),"4096"],check=True,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            out=d/"out"
            report=M["collect"](d,out,["net/sched/sch_cake.ko"])
            module=out/"modules"/"sch_cake.ko"
            return report,module.read_bytes() if module.is_file() else None

    def test_real_ext4_extracts_exact_signed_fixture(self):
        report,body=self.replay({"lib/modules/6.6/sch_cake.ko":SIGNED})
        self.assertEqual(body,SIGNED)
        self.assertEqual(report["errors"],[])
        self.assertFalse(report["cryptographic_trust_verified"])

    def test_missing_selected_module(self):
        report,body=self.replay({"lib/modules/other.ko":SIGNED})
        self.assertIsNone(body)
        self.assertTrue(report["errors"])

    def test_reject_ambiguous_or_unsigned(self):
        for data in ({"a/sch_cake.ko":SIGNED,"b/sch_cake.ko":SIGNED},{"sch_cake.ko":ELF}):
            with self.subTest(data=data):
                report,body=self.replay(data)
                self.assertIsNone(body)
                self.assertTrue(report["errors"])
