#!/usr/bin/env python3
import runpy
from pathlib import Path
import unittest

COMPARE = runpy.run_path(str(Path(__file__).with_name("audit-preview01-gki-imports.py")))["compare"]
CRC = "0x12345678"
ALT = "0x12435678"
LINKED = {"foo":{"owner":"net/provider","crc":CRC}, "setup":{"owner":"vmlinux","crc":ALT}}


def fixtures(provider="provider.ko", export_crc=CRC):
    return {"consumer.ko":{"required":{"foo":CRC,"setup":ALT},"provided":{}},
            provider:{"required":{},"provided":{"foo":export_crc}}}


class TestProvider(unittest.TestCase):
    def test_linked_and_exact_transitive_provider(self):
        result=COMPARE(LINKED,fixtures(),{"consumer.ko":["middle.ko"],"middle.ko":["provider.ko"],"provider.ko":[]})
        self.assertTrue(result["measured_byte_and_link_crc_screen_passed"])
        self.assertEqual(result["counts"]["linked_vmlinux_crc_exact"],1)
        self.assertEqual(result["counts"]["actual_packaged_provider_and_link_crc_exact"],1)

    def test_link_row_alone_not_enough(self):
        actual=fixtures()
        del actual["provider.ko"]
        result=COMPARE(LINKED,actual,{})
        self.assertIn("linked_modular_provider_not_in_artifact",str(result["unresolved_imports"]))

    def test_exact_active_provider_crc(self):
        result=COMPARE(LINKED,fixtures(export_crc=ALT),{})
        self.assertIn("packaged_provider_owner_or_crc_mismatch",str(result["unresolved_imports"]))
        self.assertIn("packaged_export_disagrees_with_link_crc",str(result["invalid_actual_exports"]))

    def test_duplicate_provider_not_disambiguated_by_crc(self):
        actual=fixtures()
        actual["another.ko"]={"required":{},"provided":{"foo":ALT}}
        result=COMPARE(LINKED,actual,{})
        self.assertIn("ambiguous_packaged_providers",str(result["unresolved_imports"]))
        self.assertFalse(result["measured_byte_and_link_crc_screen_passed"])

    def test_provider_not_reachable_is_error_when_row_exists(self):
        graph={"consumer.ko":["middle.ko"],"middle.ko":["consumer.ko"]}
        result=COMPARE(LINKED,fixtures(),graph)
        self.assertEqual(result["provider_outside_dependency_closure"],[["consumer.ko","foo","provider.ko"]])
        self.assertFalse(result["measured_byte_and_link_crc_screen_passed"])

    def test_no_name_aliasing(self):
        linked={**LINKED,"foo":{"owner":"net/gpu-tz.ko","crc":CRC}}
        result=COMPARE(linked,fixtures("gpu_tz.ko"),{})
        self.assertIn("packaged_provider_owner_or_crc_mismatch",str(result["unresolved_imports"]))

    def test_no_index_not_mistaken_for_load_test(self):
        result=COMPARE(LINKED,fixtures(),{})
        self.assertEqual(result["counts"]["packaged_crc_exact_consumer_dep_index_unavailable"],1)
        self.assertFalse(result["abi_on_device_verified"])


if __name__=="__main__":
    unittest.main()
