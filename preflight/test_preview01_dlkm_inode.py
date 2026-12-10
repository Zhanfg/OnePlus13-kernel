import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT=Path(__file__).resolve().parent.parent/"scripts"/"collect-preview01-system-dlkm.py"
if not SCRIPT.is_file():
    SCRIPT=Path(__file__).with_name(SCRIPT.name)
spec=importlib.util.spec_from_file_location("collect_preview01_system_dlkm",SCRIPT)
collector=importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)

@unittest.skipUnless(shutil.which("debugfs") and shutil.which("mke2fs"),"requires ext4 host tools")
class Ext4Extraction(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=self.root/"root"
        (self.src/"lib/modules").mkdir(parents=True)
        (self.src/"other").mkdir()
        self.image=self.root/collector.IMAGE
        self.data=(b"\x7fELF\x02\x01"+b"x"*10+b"\x01\x00\xb7\x00"+b"x"*80+
                   b"CMS"+b"\x00\x00\x02"+b"\x00"*5+(3).to_bytes(4,"big")+
                   b"~Module signature appended~\n")

    def mk(self):
        self.image.touch()
        with self.image.open("r+b") as file: file.truncate(16*1024*1024)
        subprocess.run(["mke2fs","-q","-t","ext4","-d",str(self.src),str(self.image)],check=True,
                       capture_output=True)

    def check(self):
        return collector.collect(self.root,self.root/"outputs",["kernel/test.ko"])

    def test_foreign_owner_is_not_copied(self):
        (self.src/"lib/modules/test.ko").write_bytes(self.data)
        self.mk()
        for key in ("uid","gid"):
            subprocess.run(["debugfs","-w","-R",f"set_inode_field /lib/modules/test.ko {key} 65534",
                            str(self.image)],check=True,capture_output=True)
        result=self.check()
        self.assertEqual(result["errors"],[])
        self.assertEqual(result["module_paths"],{"test.ko":["lib/modules/test.ko"]})
        self.assertEqual(result["system_dlkm_sha256"],hashlib.sha256(self.image.read_bytes()).hexdigest())
        target=self.root/"outputs/modules/test.ko"
        self.assertEqual(target.read_bytes(),self.data)
        self.assertEqual(target.stat().st_uid,os.geteuid())

    def test_reject_link_without_following(self):
        (self.src/"other/target.ko").write_bytes(self.data)
        (self.src/"lib/modules/test.ko").symlink_to("../../other/target.ko")
        self.mk()
        result=self.check()
        self.assertEqual(result["errors"],["invalid module file type or size: test.ko"])
        self.assertFalse((self.root/"outputs/modules/test.ko").exists())

    def test_reject_duplicate_exact_filename(self):
        for directory in ("lib/modules","other"):
            (self.src/directory/"test.ko").write_bytes(self.data)
        self.mk()
        result=self.check()
        self.assertEqual(result["errors"],["missing or ambiguous in exact system_dlkm: test.ko"])
        self.assertEqual(sorted(result["module_paths"]["test.ko"]),["lib/modules/test.ko","other/test.ko"])

    def test_reject_missing_signature(self):
        (self.src/"lib/modules/test.ko").write_bytes(self.data[:-1])
        self.mk()
        result=self.check()
        self.assertEqual(result["errors"],["missing AArch64 ELF or structural signature: test.ko"])
        self.assertFalse((self.root/"outputs/modules/test.ko").exists())
