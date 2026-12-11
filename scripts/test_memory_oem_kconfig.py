#!/usr/bin/env python3
import pathlib
import runpy
import unittest

R=runpy.run_path(str(pathlib.Path(__file__).with_name("check-memory-oem-kconfig.py")))
run=R["run"]
BASE=dict(R["REQUIRED"], CONFIG_TMPFS="y", CONFIG_IP_SET="m")
NEW=dict(BASE,CONFIG_CRYPTO_LZ4KD="n",CONFIG_ZRAM_CHARON_SDDC_EXPERIMENTAL="n")

class ConfigPair(unittest.TestCase):
    def test_matches_except_disabled_symbols(self):
        self.assertTrue(run(BASE,NEW)["common_kconfig_passed"])
    def test_optional_module_fails(self):
        self.assertFalse(run(BASE,dict(NEW,CONFIG_CRYPTO_LZ4KD="m"))["common_kconfig_passed"])
    def test_batch04_change_fails(self):
        self.assertIn("CONFIG_IP_SET",run(BASE,dict(NEW,CONFIG_IP_SET="n"))["differences"])
    def test_signature_gate_cannot_disappear(self):
        new=dict(NEW)
        new.pop("CONFIG_MODULE_SIG_PROTECT")
        self.assertFalse(run(BASE,new)["common_kconfig_passed"])
    def test_unrelated_disabled_symbol_not_whitelisted(self):
        self.assertFalse(run(BASE,dict(NEW,CONFIG_UNRELATED="n"))["common_kconfig_passed"])
    def test_repeated_baseline_cannot_pass_as_candidate(self):
        self.assertFalse(run(BASE,BASE)["common_kconfig_passed"])

if __name__=="__main__":
    unittest.main()
