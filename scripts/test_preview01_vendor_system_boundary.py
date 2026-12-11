#!/usr/bin/env python3
from pathlib import Path
import runpy
import hashlib
import unittest

trace = runpy.run_path(str(Path(__file__).with_name("audit-preview01-vendor-system-boundary.py")))["trace"]
def sha(data): return hashlib.sha256(data).hexdigest()
C = {"roots":lambda s:s.splitlines(),"dep_graph":lambda s:{a:b.split() for a,_,b in
     (row.partition(":") for row in s.splitlines())},"sha":sha,"path_name":lambda s:s}
CRC="0x12345678"
LINKED={"x":{"owner":"net/rfkill","crc":CRC}}
ACT={"rfkill.ko":{"provided":{"x":CRC}}}
def layer(filename, root="", dep="", imported=None):
    def wrap(s): return {"text":s,"sha256":sha(s.encode())}
    return {"modules":{"prefix/"+filename:{"modversions":imported or {}}},
            "load_indexes":{"prefix/modules.load":wrap(root),"prefix/modules.dep":wrap(dep)}}
def fixture(early=False, linked_vendor=True):
    return {"partitions":{
        "system_dlkm":layer("rfkill.ko"),
        "vendor_boot":layer("early.ko","early.ko" if early else "","early.ko:",{"x":CRC}),
        "vendor_dlkm":layer("radio.ko","radio.ko","radio.ko:"+(" rfkill.ko" if linked_vendor else ""),{"x":CRC})}}
class Boundary(unittest.TestCase):
    def test_vendor_normal_uses_candidate_system_module(self):
        r=trace(fixture(),ACT,LINKED,{"rfkill.ko"},C)
        self.assertTrue(r["scope_passed"])
        self.assertEqual(len(r["cross_partition_imports"]),2)
        self.assertFalse(r["boot_mount_order_verified"])
    def test_early_cross_partition_import(self):
        r=trace(fixture(early=True),ACT,LINKED,{"rfkill.ko"},C)
        self.assertIn("system_provider_referenced_in_vendor_ramdisk_static_normal_path",str(r["issues"]))
    def test_existing_stock_repeat_is_preserved(self):
        stock=fixture()
        text="radio.ko\nradio.ko"
        stock["partitions"]["vendor_dlkm"]["load_indexes"]["prefix/modules.load"]={"text":text,"sha256":sha(text.encode())}
        r=trace(stock,ACT,LINKED,{"rfkill.ko"},C)
        self.assertTrue(r["scope_passed"])
        self.assertEqual(r["existing_stock_duplicate_root_entries"]["vendor_dlkm"],{"radio.ko":2})
    def test_wrong_crc(self):
        r=trace(fixture(),{"rfkill.ko":{"provided":{"x":"0xdeadbeef"}}},LINKED,{"rfkill.ko"},C)
        self.assertIn("candidate_provider_not_unique_exact_link_owner_and_crc",str(r["issues"]))
    def test_unreached_replacement_provider(self):
        r=trace(fixture(),ACT,LINKED,set(),C)
        self.assertIn("candidate_system_index_does_not_reach_provider",str(r["issues"]))
    def test_missing_stock_vendor_edge(self):
        r=trace(fixture(linked_vendor=False),ACT,LINKED,{"rfkill.ko"},C)
        self.assertIn("stock_normal_vendor_index_does_not_reach_provider",str(r["issues"]))
    def test_same_filename_on_disjoint_partition(self):
        stock=fixture()
        stock["partitions"]["vendor_dlkm"]["modules"]["dup/rfkill.ko"]={"modversions":{}}
        r=trace(stock,ACT,LINKED,{"rfkill.ko"},C)
        self.assertEqual(r["exact_duplicate_candidate_and_vendor_basenames"],["rfkill.ko"])
        self.assertFalse(r["scope_passed"])

if __name__=="__main__":
    unittest.main()
