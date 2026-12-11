#!/usr/bin/env python3
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

P=Path(__file__).parent
S=runpy.run_path(str(P/"stage-memory-oem-full.py"))
A=runpy.run_path(str(P/"check-memory-oem-full.py"))

class Scope(unittest.TestCase):
    def test_excludes_16k_and_marks_ambiguous(self):
        with tempfile.TemporaryDirectory() as work:
            d=Path(work)
            for cfg,label,crc in (("config1","common/kernel_aarch64","0x12345678"),
                 ("config2","common/kernel_aarch64","0x22345678"),
                 ("config1","common/kernel_aarch64_16k","0x00000000"),
                 ("config1","msm-kernel/sun_perf","0x12345678")):
                p=d/f"bazel-out/{cfg}/bin/{label}/Module.symvers"
                p.parent.mkdir(parents=True)
                p.write_text(f"{crc}\tfoo\tvmlinux\tEXPORT_SYMBOL\t\n")
            report=A["scope"](d,d)
            self.assertEqual(report["common"]["distinct_parseable_tables"],2)
            self.assertFalse((d/"common-4k.Module.symvers").exists())
            self.assertTrue((d/"msm-4k.Module.symvers").is_file())

    def test_module_inventory_does_not_require_same_signer_bytes(self):
        self.assertEqual(A["module_paths"](("ab"*32+"  ./m.ko\n").encode()),{"./m.ko"})

    def test_module_inventory_traversal_fails(self):
        with self.assertRaises(ValueError):
            A["module_paths"](("ab"*32+"  ./../m.ko\n").encode())

class Overlay(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d=Path(td.name)
        self.git("init","-q")
        cfg=self.d/S["CFG"]
        cfg.parent.mkdir(parents=True)
        cfg.write_text("CONFIG_ZRAM=m\n")
        self.git("add",".")
        self.base=self.git("write-tree")
        self.payload=b"experimental source\n"
        self.path="drivers/block/zram/charon_test.c"
        f=self.d/self.path
        f.parent.mkdir(parents=True)
        f.write_bytes(self.payload)
        self.git("add",".")
        expected=self.git("write-tree")
        f.unlink()
        self.git("update-index","--remove",self.path)
        self.lock={"source":{"oem_tree":self.base,"memory_candidate":"a"*40,"oem_parent":"b"*40},
                "candidate_commit":"c"*40,"candidate_tree":expected,
                "retained_config_blob":S["blob"](cfg.read_bytes()),
                "immutable_source_changes":[{"path":self.path,"mode":"100644","type":"blob",
                                             "sha":S["blob"](self.payload)}]}

    def git(self,*parts):
        return subprocess.check_output(["git","-C",str(self.d),*parts],text=True).strip()

    def apply(self,data):
        return S["stage"](self.d,self.lock,lambda c,n:data,expected_count=1)

    def test_exact_tree(self):
        self.assertEqual(self.apply(self.payload),"c"*40)
        self.assertEqual(self.git("write-tree"),self.lock["candidate_tree"])

    def test_bad_hash_is_rejected_before_editing(self):
        with self.assertRaisesRegex(ValueError,"candidate blob drift"):
            self.apply(b"incorrect")
        self.assertFalse((self.d/self.path).exists())

    def test_unlisted_gki_config_cannot_be_changed(self):
        self.lock["immutable_source_changes"][0]["path"]=S["CFG"]
        with self.assertRaisesRegex(ValueError,"unexpected projection path"):
            self.apply(self.payload)

if __name__=="__main__":
    unittest.main()
