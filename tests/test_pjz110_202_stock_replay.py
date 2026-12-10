import copy
from pathlib import Path
import runpy
import unittest

M = runpy.run_path(str(Path(__file__).parents[1] / "scripts/replay-pjz110-202-stock-abi.py"))
H, I = M["HOOK"], M["ITER"]
CRC, OTHER = "0xb74f2db0", "0x12345678"


def row(crc=CRC, owner="vmlinux"):
    return {"crc": crc, "owner": owner, "export": "EXPORT_SYMBOL_GPL", "namespace": ""}


def module(name, imports, digest):
    return {"modversions": imports, "info": {"name": [name]}, "sha256": digest}


class TestExactStockReplay(unittest.TestCase):
    def setUp(self):
        zram = "modules/oplus_bsp_zram_opt.ko"
        self.index = {"partitions": {
            "vendor_boot": {"modules": {zram: module("oplus_bsp_zram_opt", {H: CRC, "peer": OTHER}, "a"*64),
                                        "modules/p.ko": module("p", {}, "b"*64)}},
            "vendor_dlkm": {"modules": {zram: module("oplus_bsp_zram_opt", {H: CRC}, "a"*64)}},
            "system_dlkm": {"modules": {"modules/p.ko": module("p", {}, "b"*64)}},
        }}
        self.record = {"peer": {
            "reference": None, "stock_consumers": [["vendor_boot", zram, OTHER]],
            "actual_stock_exporters": [["vendor_boot", "modules/p.ko", OTHER, "p", "b"*64],
                                       ["system_dlkm", "modules/p.ko", OTHER, "p", "b"*64]]
        }}
        self.valid = {H: row(), I: row(OTHER)}

    def screen(self, rows):
        return M["compare"](self.index, self.record, rows)

    def test_stock_provider_copies_are_coalesced_but_result_is_never_flashable(self):
        result = self.screen(self.valid)
        self.assertTrue(result["offline_stock_import_screen_passed"])
        self.assertEqual(result["counts"]["candidate_vmlinux_crc_exact"], 2)
        self.assertEqual(result["counts"]["retained_stock_provider_crc_exact_load_order_not_checked"], 1)
        self.assertFalse(result["target_firmware_abi_verified"])
        self.assertFalse(result["flashable"])

    def test_vmlinux_crc_mismatch_cannot_be_overridden_by_stock_match(self):
        result = self.screen({**self.valid, H: row(OTHER)})
        self.assertEqual(result["counts"]["candidate_vmlinux_crc_mismatch"], 2)
        self.assertFalse(result["offline_stock_import_screen_passed"])

    def test_trace_iterator_must_be_generated(self):
        result = self.screen({H: row()})
        self.assertEqual([b["symbol"] for b in result["blockers"]], [I])

    def test_stock_source_identity_and_new_modular_conflict_fail_closed(self):
        result = self.screen({**self.valid, "peer": row(CRC, "other")})
        self.assertEqual(result["counts"]["candidate_modular_row_changed"], 1)
        old = copy.deepcopy(self.record)
        self.record["peer"]["actual_stock_exporters"][0][4] = "c"*64
        with self.assertRaisesRegex(ValueError, "not tied"):
            self.screen(self.valid)
        self.record = old
        self.index["partitions"]["system_dlkm"]["modules"]["modules/p.ko"]["sha256"] = "c"*64
        self.record["peer"]["actual_stock_exporters"][1][4] = "c"*64
        result = self.screen(self.valid)
        self.assertEqual(result["counts"]["stock_provider_not_unique_or_missing"], 1)


if __name__ == "__main__":
    unittest.main()
