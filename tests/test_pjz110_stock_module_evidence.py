import runpy
import tempfile
import unittest
from pathlib import Path

M=runpy.run_path(str(Path(__file__).parents[1]/"scripts/collect-pjz110-stock-module-evidence.py"))
H=b"\x7fELF\x02\x01"+bytes(10)+b"\x01\x00\xb7\x00"+bytes(44)

def fake(*a):
    return "name: fake\nvermagic: 6.6.118 SMP\ndepends: debug-regulator\n" if a[0]=="modinfo" else "0xaa007733 module_layout\n"

class Intake(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for p in M["PARTITIONS"]:
            (self.root/p).mkdir()
            (self.root/p/"qcom_pm8008-regulator.ko").write_bytes(H)
        (self.root/"vendor_dlkm"/"qcom-pm8008-regulator.ko").write_bytes(H+b"x")
        (self.root/"vendor_boot"/"modules.load").write_text("qcom_pm8008-regulator.ko\n")
    def collect(self, run=fake):
        return M["collect"](self.root,"PJZ110_17.0.1.202(CN01)","test/device/device:17/build/incr:user/test-keys",run)
    def test_exact_paths_hashes_and_scope(self):
        r=self.collect()
        self.assertFalse(r["target_abi_verified"])
        self.assertFalse(r["flashable"])
        modules=r["partitions"]["vendor_dlkm"]["modules"]
        self.assertEqual(set(modules),{"qcom_pm8008-regulator.ko","qcom-pm8008-regulator.ko"})
        self.assertNotEqual(*(v["sha256"] for v in modules.values()))
        self.assertEqual(modules["qcom-pm8008-regulator.ko"]["modversions"],{"module_layout":"0xaa007733"})
    def test_reject_symlink_module_and_compressed(self):
        d=self.root/"system_dlkm"
        p=d/"other.ko"
        p.symlink_to(d/"qcom_pm8008-regulator.ko")
        with self.assertRaises(ValueError):
            self.collect()
        p.unlink()
        (d/"unknown.ko.zst").write_bytes(b"zstd")
        with self.assertRaises(ValueError):
            self.collect()
    def test_reject_duplicate_or_incomplete(self):
        with self.assertRaises(ValueError):
            self.collect(lambda *a: fake(*a)*2 if a[0]=="modprobe" else fake(*a))
        (self.root/"vendor_boot"/"qcom_pm8008-regulator.ko").unlink()
        with self.assertRaises(ValueError):
            self.collect()

if __name__=="__main__":
    unittest.main()
