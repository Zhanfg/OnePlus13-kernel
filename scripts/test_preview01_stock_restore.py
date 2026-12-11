#!/usr/bin/env python3
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

SCRIPT=Path(__file__).with_name("verify-pjz110-202-stock-restore.py")
M=runpy.run_path(str(SCRIPT))

class TestRestore(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.data=b"test image bytes"
        self.file=self.root/"system_dlkm.img"
        self.spec={"system_dlkm.img":(len(self.data),sha256(self.data).hexdigest(),b"")}

    def check(self):
        r=M["verify"](self.root,self.spec)
        self.assertFalse(r["flashable"])
        return r["images"][self.file.name]["status"]

    def test_exact_blob_no_filesystem_guess(self):
        self.file.write_bytes(self.data)
        self.assertEqual(self.check(),"exact_stock_bytes")

    def test_same_length_mutation(self):
        self.file.write_bytes(self.data[:-1]+b"!")
        self.assertEqual(self.check(),"digest_mismatch")

    def test_truncated(self):
        self.file.write_bytes(self.data[:-1])
        self.assertEqual(self.check(),"size_mismatch")

    def test_symlink_never_substitutes(self):
        actual=self.root/"elsewhere.img"
        actual.write_bytes(self.data)
        self.file.symlink_to(actual)
        self.assertEqual(self.check(),"unavailable_or_unsafe")

    def test_fifo_never_blocks(self):
        os.mkfifo(self.file)
        self.assertEqual(self.check(),"not_regular")

    def test_stated_profile_controls_exact_selection(self):
        r=subprocess.run([sys.executable,str(SCRIPT),str(self.root),"--scope","charon66-paired"],
                         capture_output=True,text=True,timeout=3)
        self.assertEqual(r.returncode,1,r.stderr)
        result=json.loads(r.stdout)
        self.assertEqual(set(result["images"]),{"boot.img","vendor_boot.img","init_boot.img","system_dlkm.img","vbmeta.img"})
        self.assertFalse(result["offline_stock_image_bytes_verified"])
        self.assertTrue(all(row["status"]=="missing" for row in result["images"].values()))

    def test_wrong_vbmeta_header_distinct_from_hash(self):
        bad=b"AAVB"
        self.file.write_bytes(bad)
        self.spec[self.file.name]=(len(bad),sha256(bad).hexdigest(),b"AVB0")
        self.assertEqual(self.check(),"header_mismatch")

if __name__=="__main__":
    unittest.main()
