#!/usr/bin/env python3
import runpy
from pathlib import Path
import unittest

A=runpy.run_path(str(Path(__file__).with_name("audit-preview01-stock-avb-boundary.py")))

def inputs():
    key="test-key"
    root={"flags":0,"signature_self_consistent":True,"chain_descriptors":{
        n:{"key_sha256":key,"rollback_index_location":i} for i,n in
        enumerate(("recovery","boot","dtbo","vbmeta_system","vbmeta_vendor"),1)}}
    avb={"vbmeta":root}
    for n in ("boot","dtbo","vbmeta_system","vbmeta_vendor"):
        avb[n]={"flags":0,"signature_self_consistent":True,"same_key_as_parent_descriptor":True,"key_sha256":key}
    return {
      "stock":{"build":A["TARGET"],"fingerprint":"test","content_descriptor_verified":dict(A["OWNER"]),
               "selected_partitions":{"boot":{"sha256":"stock-boot"}},"embedded_avb":avb},
      "ota":{"build":A["TARGET"],"fingerprint":"test","vendor_trust_verified":False,
             "independent_avb_key_anchor":False},
      "cohort":{"source":"test-66","control":"test-66-control","offline_exact_root_closure_passed":True,
                "flashable":False},
      "nxt":{"stock_target":A["TARGET"],"run":48647520532,"flashable":False,"candidate_control":"test-618",
             "embedded_cert":{"oem_or_device_trust_verified":False},
             "images":{"boot.img":{"sha256":"new-boot"},"boot-full.img":{"sha256":"new-full-boot"}}}
    }

class TestAVB(unittest.TestCase):
    def test_gki_partition_restore_and_offline_only(self):
        r=A["gate"](**inputs())
        self.assertFalse(r["flashable"])
        self.assertFalse(r["charon66"]["boot_only_with_existing_stock_system_dlkm_admitted"])
        self.assertEqual(r["rollback"]["same_firmware_stock_partitions_for_66_pair"],["boot","system_dlkm"])

    def test_wrong_chain_key(self):
        x=inputs()
        x["stock"]["embedded_avb"]["boot"]["key_sha256"]="wrong"
        with self.assertRaisesRegex(ValueError,"descendant signature or key"):
            A["gate"](**x)

    def test_descriptor_location_mismatch(self):
        x=inputs()
        x["stock"]["content_descriptor_verified"]["system_dlkm"]="vbmeta_system"
        with self.assertRaisesRegex(ValueError,"content-descriptor map"):
            A["gate"](**x)

    def test_missing_stock_anchor_not_promoted(self):
        x=inputs()
        x["ota"]["vendor_trust_verified"]=True
        with self.assertRaisesRegex(ValueError,"verification scope"):
            A["gate"](**x)

    def test_module_signer_not_avb(self):
        x=inputs()
        x["nxt"]["embedded_cert"]["oem_or_device_trust_verified"]=True
        with self.assertRaisesRegex(ValueError,"signature scope"):
            A["gate"](**x)

    def test_candidate_stock_mix_rejected(self):
        x=inputs()
        x["nxt"]["images"]["boot.img"]["sha256"]="stock-boot"
        with self.assertRaisesRegex(ValueError,"boot identities"):
            A["gate"](**x)

if __name__=="__main__":
    unittest.main()
