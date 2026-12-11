import hashlib
import io
import json
from pathlib import Path
import runpy
import unittest
import zipfile

M=runpy.run_path(str(Path(__file__).parents[1]/"scripts/audit-preview01-gki-cohort.py"))
ROOTS=("rtl8150.ko","bluetooth.ko","9pnet_fd.ko")
TEXT="\n".join(ROOTS)+"\n"
STOCK={"partitions":{"system_dlkm":{
    "modules":{f"lib/modules/{x}":{} for x in ROOTS},
    "load_indexes":{"lib/modules/modules.load":{"text":TEXT,"sha256":hashlib.sha256(TEXT.encode()).hexdigest()}},
}}}
DEPS="rtl8150.ko:\nbluetooth.ko: kernel/radio.ko\n9pnet_fd.ko:\nkernel/radio.ko:\n"
SET=set(ROOTS)|{"radio.ko"}


class CohortAuditTest(unittest.TestCase):
    def test_exact_closure_and_dependency_order(self):
        r=M["audit"](STOCK,SET,{"modules.load":TEXT,"modules.dep":DEPS},set())
        self.assertTrue(r["offline_exact_root_closure_passed"])
        order=r["candidate_root_graph"]["dependency_first_order"]
        self.assertLess(order.index("radio.ko"),order.index("bluetooth.ko"))
        self.assertFalse(r["cryptographic_signature_verified"])
        self.assertFalse(r["flashable"])

    def test_candidate_load_index_does_not_reach_a_present_stock_root(self):
        r=M["audit"](STOCK,SET,{"modules.load":TEXT.replace("bluetooth.ko\n",""),"modules.dep":DEPS},set())
        self.assertEqual(r["stock_not_reached_by_candidate_index"],["bluetooth.ko"])
        self.assertFalse(r["offline_exact_root_closure_passed"])

    def test_missing_module_needs_exact_spelling_and_dep_row(self):
        r=M["audit"](STOCK,(SET-{"9pnet_fd.ko"})|{"9pnet-fd.ko"},
                     {"modules.load":TEXT,"modules.dep":DEPS.replace("kernel/radio.ko:\n","")},set())
        self.assertFalse(r["offline_exact_root_closure_passed"])
        self.assertIn(["load_root","9pnet_fd.ko","exact_module_missing"],r["stock_root_graph"]["errors"])
        self.assertIn(["bluetooth.ko","radio.ko","exact_dep_row_missing"],r["stock_root_graph"]["errors"])

    def test_dependency_cycle_and_alias_collision_rejected(self):
        r=M["audit"](STOCK,SET|{"9pnet-fd.ko"},
                     {"modules.load":TEXT,"modules.dep":DEPS.replace("kernel/radio.ko:","kernel/radio.ko: bluetooth.ko")},
                     set())
        self.assertIn(["radio.ko","bluetooth.ko","cycle"],r["candidate_root_graph"]["errors"])
        self.assertEqual(r["exact_filename_collisions"],[["9pnet-fd.ko","9pnet_fd.ko"]])
        self.assertFalse(r["offline_exact_root_closure_passed"])

    def test_traversal_and_duplicate_dep_rows(self):
        for bad in ("a.ko: ../../p.ko\n","a.ko:\nother/a.ko:\n"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                M["dep_graph"](bad)

    def test_wrong_archive_member_hash_rejected(self):
        src={"modules":{"blue.ko":{"source_path":"lib/modules/blue.ko","bytes":4,"sha256":"0"*64}},
             "indexes":{},"flashable":False,"total_bytes":4}
        b=io.BytesIO()
        with zipfile.ZipFile(b,"w") as z:
            z.writestr("gki-cohort/inventory.json",json.dumps(src))
            z.writestr("gki-cohort/modules/blue.ko",b"fake")
        with zipfile.ZipFile(b) as z, self.assertRaisesRegex(ValueError,"digest mismatch"):
            M["load_cohort"](z)
