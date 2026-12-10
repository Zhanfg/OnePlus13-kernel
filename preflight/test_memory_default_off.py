import runpy
import unittest
from pathlib import Path

gate = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-memory-default-off.py"))
def delta(a,b):
    pins = {"CONFIG_"+k:"y" for k in
            ("ARM64_4K_PAGES","ZRAM_DEF_COMP_LZ4","MODVERSIONS","MODULE_SIG","MODULE_SIG_PROTECT","MODULE_SIG_ALL","SECURITY_SELINUX")}
    pins.update(CONFIG_ZRAM="m", CONFIG_ZRAM_DEF_COMP='"lz4"')
    return gate["config_delta"]({**pins,**a},{**pins,**b})

class TestDefaultOff(unittest.TestCase):
    def test_accept_new_disabled_only(self):
        self.assertEqual(delta({},{"CONFIG_CRYPTO_LZ4KD":"n","CONFIG_ZRAM_CHARON_WB_PACK_FIXTURE":"n"}),[])
    def test_reject_modules_or_fixture_active(self):
        for k,v in (("CONFIG_CRYPTO_LZ4KD","m"),("CONFIG_CHARON_KCOMPRESSD_FIXTURE","y")):
            with self.assertRaises(ValueError):
                delta({}, {k:v})
    def test_keep_other_symbols_strict(self):
        self.assertEqual(delta({"CONFIG_SWAP":"y"},{"CONFIG_SWAP":"n","CONFIG_DIFFERENT":"n"}),
                         ["CONFIG_DIFFERENT","CONFIG_SWAP"])
    def test_require_stock_module_and_algorithm(self):
        for drift in ({"CONFIG_ZRAM":"y"}, {"CONFIG_ZRAM_DEF_COMP":'"zstd"'}):
            with self.assertRaises(ValueError):
                delta(drift, drift)
    def test_require_signing(self):
        with self.assertRaises(ValueError):
            delta({},{"CONFIG_MODULE_SIG":"n"})
