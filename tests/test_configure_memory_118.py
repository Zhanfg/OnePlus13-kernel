import importlib.util
import tempfile
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location("memory",Path(__file__).resolve().parents[1]/"scripts/configure-memory-118.py")
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class MemoryConfig(unittest.TestCase):
    def test_stock_and_lz4(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"config"
            original="CONFIG_ZRAM=m\nCONFIG_ZRAM_WRITEBACK=y\n"
            p.write_text(original)
            mod.configure(p,"stock")
            self.assertEqual(p.read_text(),original)
            mod.configure(p,"memory-lz4")
            self.assertEqual(p.read_text(),"CONFIG_ZRAM=m\nCONFIG_ZRAM_DEF_COMP_LZ4=y\nCONFIG_ZRAM_WRITEBACK=y\n")
            with self.assertRaises(ValueError):mod.configure(p,"memory-lz4")
    def test_reject_unexpected_module_state(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"config"
            p.write_text("CONFIG_ZRAM=y\n")
            with self.assertRaises(ValueError):mod.configure(p,"memory-lz4")
            self.assertEqual(p.read_text(),"CONFIG_ZRAM=y\n")
