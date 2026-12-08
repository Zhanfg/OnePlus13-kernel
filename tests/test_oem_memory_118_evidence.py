import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

from test_oem_build_evidence import CONFIG, SYMVERS


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/compare-build-evidence.py"
TOOL = runpy.run_path(str(SCRIPT))
compare = TOOL["compare_oem_memory"]
STOCK = CONFIG + b'CONFIG_ZRAM_DEF_COMP_LZORLE=y\n# CONFIG_ZRAM_DEF_COMP_LZ4 is not set\nCONFIG_ZRAM_DEF_COMP="lzo-rle"\n'
LZ4 = CONFIG + b'# CONFIG_ZRAM_DEF_COMP_LZORLE is not set\nCONFIG_ZRAM_DEF_COMP_LZ4=y\nCONFIG_ZRAM_DEF_COMP="lz4"\n'
PATCH = b'''diff --git a/arch/arm64/configs/gki_defconfig b/arch/arm64/configs/gki_defconfig
--- a/arch/arm64/configs/gki_defconfig
+++ b/arch/arm64/configs/gki_defconfig
@@ -1 +1,2 @@
 CONFIG_ZRAM=m
+CONFIG_ZRAM_DEF_COMP_LZ4=y
'''


class OemMemoryEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        manifest = ('<manifest><remote name="origin" fetch="https://example.test/"/><default remote="origin"/>' +
                    ''.join(f'<project path="{p}" name="tree{i}" revision="{i:040x}"/>' for i, p in
                            enumerate(["."] + [f"tree{i}" for i in range(34)])) + '</manifest>').encode()
        original = b"CONFIG_ZRAM=m\n"
        overrides = patch.dict(compare.__globals__, {
            "OEM_MANIFEST": hashlib.sha256(manifest).hexdigest(),
            "MEMORY_STOCK_DEFCONFIG": hashlib.sha1(f"blob {len(original)}\0".encode() + original).hexdigest(),
        })
        overrides.start()
        self.addCleanup(overrides.stop)
        self.stock, self.memory = root / "stock", root / "memory"
        paths = {
            "control.sha": b"a" * 40 + b"\n",
            "Image.sha256": (("b" * 64) + "  /runner" + TOOL["OEM_IMAGE"] + "\n").encode(),
            "Module.symvers": SYMVERS, "modules.load": b"alpha.ko\n",
        }
        for folder, config, files in (
            (self.stock, STOCK, {
                "resolved.xml": manifest, "build-profile.txt": b"official-control\n",
                "sync.ok": paths["control.sha"],
                "Module.symvers.sha256": (hashlib.sha256(SYMVERS).hexdigest()+"  Module.symvers\n").encode(),
            }),
            (self.memory, LZ4, {
                "resolved.xml": manifest.replace(b'path="."', b'path="./"'),
                "profile.txt": b"memory-lz4\n", "oem.gki_defconfig": original,
                "memory-config.diff": PATCH,
            }),
        ):
            folder.mkdir()
            for name, content in {**paths, **files, "final.config": config}.items():
                (folder / name).write_bytes(content)

    def test_expected_delta_and_exact_exports(self):
        report, status = compare(self.stock, self.memory)
        self.assertEqual(status, 0)
        self.assertEqual(set(report["comparisons"].values()), {"match"})
        self.assertFalse(report["artifact_zip_digests_verified"])

    def test_module_or_config_drift_is_not_a_pass(self):
        (self.memory / "modules.load").write_bytes(b"beta.ko\n")
        (self.memory / "final.config").write_bytes(LZ4 + b"# CONFIG_SOMETHING is not set\n")
        report, status = compare(self.stock, self.memory)
        self.assertEqual(status, 1)
        self.assertEqual(report["comparisons"]["modules_load_bytes"], "different")
        self.assertEqual(report["comparisons"]["only_expected_memory_config_delta"], "different")

    def test_wrong_source_diff_or_manifest_fails(self):
        (self.memory / "memory-config.diff").write_bytes(PATCH + b"+CONFIG_COMPAT=y\n")
        with self.assertRaisesRegex(ValueError, "unexpected memory source diff"):
            compare(self.stock, self.memory)
        (self.memory / "memory-config.diff").write_bytes(PATCH)
        f = self.memory / "resolved.xml"
        f.write_bytes(f.read_bytes().replace(b"example.test", b"other.test"))
        with self.assertRaisesRegex(ValueError, "official paired project set"):
            compare(self.stock, self.memory)
