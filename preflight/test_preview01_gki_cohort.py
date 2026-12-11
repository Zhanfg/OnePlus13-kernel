import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest

CHECK=runpy.run_path(str(Path(__file__).parents[1]/"scripts/capture-preview01-gki-cohort.py"))
MAGIC=b"\x7fELF\x02\x01"+b"\0"*10+b"\x01\x00\xb7\x00"
FIXTURE=(MAGIC+b"fixture-body"+b"fixture-pkcs7"+b"\0\0\2"+b"\0"*5+
         len(b"fixture-pkcs7").to_bytes(4,"big")+b"~Module signature appended~\n")


@unittest.skipUnless(shutil.which("mke2fs") and shutil.which("debugfs"),"requires ext4 fixture tools")
class CohortTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.w=Path(self.tmp.name)
        self.root=self.w/"input"
        self.mods=self.root/"lib/modules"
        self.mods.mkdir(parents=True)
        self.out=self.w/"capture"
        self.image=self.w/"system_dlkm.flatten.ext4.img"
        for n in ("bluetooth.ko","rtl8150.ko","9pnet_fd.ko"):
            (self.mods/n).write_bytes(FIXTURE)
        (self.mods/"modules.dep").write_text("bluetooth.ko:\n")
        (self.mods/"modules.load").write_text("bluetooth.ko\n")
        (self.mods/"modules.softdep").write_bytes(b"")
        (self.mods/"do-not-copy.pem").write_text("not a module or index")

    def go(self):
        self.image.touch()
        with self.image.open("r+b") as f: f.truncate(8*1024*1024)
        subprocess.run(["mke2fs","-q","-F","-t","ext4","-d",str(self.root),str(self.image)],
                       check=True,capture_output=True,timeout=15)
        return CHECK["collect"](self.image,self.out)

    def test_named_modules_indexes_and_no_partition_or_unrelated_file(self):
        z=self.go()
        self.assertEqual(sorted(z["modules"]),["9pnet_fd.ko","bluetooth.ko","rtl8150.ko"])
        self.assertEqual(sorted(z["indexes"]),["modules.dep","modules.load","modules.softdep"])
        self.assertEqual(z["modules"]["bluetooth.ko"]["sha256"],hashlib.sha256(FIXTURE).hexdigest())
        self.assertEqual(z["missing_stock_direct_roots_under_review"],[])
        self.assertEqual(z["missing_or_empty_core_indexes"],[])
        self.assertFalse(z["cryptographic_signature_verified"])
        self.assertFalse(z["flashable"])
        self.assertFalse(any(p.suffix in (".img",".pem") for p in self.out.rglob("*")))

    def test_missing_root_and_load_index_are_explicit(self):
        (self.mods/"bluetooth.ko").unlink()
        (self.mods/"modules.load").unlink()
        z=self.go()
        self.assertEqual(z["missing_stock_direct_roots_under_review"],["bluetooth.ko"])
        self.assertEqual(z["missing_or_empty_core_indexes"],["modules.load"])

    def test_duplicate_basenames_rejected(self):
        (self.root/"other").mkdir()
        (self.root/"other/bluetooth.ko").write_bytes(FIXTURE)
        with self.assertRaisesRegex(ValueError,"ambiguous"): self.go()

    def test_does_not_copy_symlink_modules(self):
        (self.mods/"alias.ko").symlink_to("bluetooth.ko")
        with self.assertRaisesRegex(ValueError,"non-regular"): self.go()

    def test_rejects_module_without_signature(self):
        (self.mods/"no.ko").write_bytes(MAGIC+b"no trailer")
        with self.assertRaisesRegex(ValueError,"structural signature"): self.go()

    def test_compressed_cohort_cannot_silently_disappear(self):
        (self.mods/"optional.ko.zst").write_bytes(b"stub")
        with self.assertRaisesRegex(ValueError,"compressed"): self.go()
