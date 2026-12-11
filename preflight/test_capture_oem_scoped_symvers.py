#!/usr/bin/env python3
import hashlib
from pathlib import Path
import tempfile
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "scripts"))
from capture_oem_scoped_symvers import capture

MOCK = b"0x12345678\texample\tvmlinux\tEXPORT_SYMBOL\t\n"

class ScopedCapture(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.cache=self.base/"bazel-cache"
        self.root=self.cache/("a"*32)/"execroot"/"_main"
        self.out=self.base/"evidence"
        self.out.mkdir()

    def fixture(self, suffix, arch="k8-fastbuild", data=MOCK):
        p=self.root/"bazel-out"/arch/"bin"/suffix
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(data)
        return p

    def manifests(self, rows, distribution="sun_perf_dist"):
        return self.fixture("msm-kernel/"+distribution+".runfiles_manifest",
                            data=("".join(f"{n} {v}\n" for n,v in rows)).encode())

    def read(self):
        return capture(self.cache,self.out,lambda raw:{1:raw} if raw==MOCK else {})

    def test_per_target_actual_runfiles(self):
        c=self.fixture("common/kernel_aarch64/Module.symvers")
        m=self.fixture("msm-kernel/sun_perf/Module.symvers","k8-fastbuild-ST-42")
        self.manifests([("_main/common/kernel_aarch64/Module.symvers", c.relative_to(self.root)),
                        ("kernel/msm-kernel/sun_perf/Module.symvers", m)])
        r=self.read()
        for k in ("common","msm"):
            self.assertEqual(r[k]["retained_sha256"],hashlib.sha256(MOCK).hexdigest())
            self.assertEqual((self.out/f"{k}-4k.Module.symvers").read_bytes(),MOCK)
        self.assertIn("k8-fastbuild-ST-42",r["msm"]["configured_output_path"])

    def test_16k_dist_and_output_never_substitute(self):
        m=self.fixture("msm-kernel/sun16k_perf/Module.symvers")
        self.manifests([("_main/msm-kernel/sun16k_perf/Module.symvers",m)],"sun16k_perf_dist")
        self.assertEqual(self.read()["msm"]["reason"],"absent")
        self.manifests([("_main/msm-kernel/sun_perf/Module.symvers",m)])
        self.assertEqual(self.read()["msm"]["reason"],"manifest or linked output invalid")

    def test_zero_manifests_even_with_output_does_not_guess(self):
        self.fixture("common/kernel_aarch64/Module.symvers")
        self.assertNotIn("retained_sha256",self.read()["common"])

    def test_two_dist_configurations_even_with_equal_bytes_refused(self):
        f="common/kernel_aarch64/Module.symvers"
        c=self.fixture(f)
        d=self.fixture(f,"k8-fastbuild-ST-42")
        self.manifests([("_main/"+f,c),("_main/"+f,d)])
        self.assertEqual(self.read()["common"]["reason"],"ambiguous configuration")

    def test_leaf_symlink_cannot_alias_alternate_config(self):
        f="common/kernel_aarch64/Module.symvers"
        real=self.fixture(f,"k8-fastbuild-ST-42")
        alias=self.fixture(f)
        alias.unlink()
        alias.symlink_to(real)
        self.manifests([("_main/"+f,alias)])
        self.assertEqual(self.read()["common"]["reason"],"manifest or linked output invalid")

    def test_identical_manifest_views_not_ambiguous(self):
        f="common/kernel_aarch64/Module.symvers"
        c=self.fixture(f)
        manifest=self.manifests([("_main/"+f,c)])
        self.fixture("msm-kernel/sun_perf_dist.runfiles/MANIFEST",data=manifest.read_bytes())
        r=self.read()["common"]
        self.assertEqual(r["dist_manifests_read"],2)
        self.assertEqual(r["matching_output_paths"],1)
        self.assertEqual(len(r["source_manifest_sha256"]),1)

if __name__=="__main__":
    unittest.main()
