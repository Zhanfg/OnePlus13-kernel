import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/compare-build-evidence.py"
TOOL = runpy.run_path(str(SCRIPT))
load_oem = TOOL["load_oem"]
compare_oem = TOOL["compare_oem"]
CONFIG = b"".join(f"CONFIG_{name}=y\n".encode() for name in (
    "ARM64_4K_PAGES", "SCHED_CLASS_EXT", "MODVERSIONS", "MODULE_SIG",
    "MODULE_SIG_PROTECT", "SECURITY_SELINUX",
))
SYMVERS = b"0x12345678\tsymbol\tvmlinux\tEXPORT_SYMBOL\t\n"


def digest(content):
    return hashlib.sha256(content).hexdigest()


class OemBuildEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = b"<manifest/>\n"
        self.replay = {"hibernate": b"fixture hibernate\n", "dma": b"fixture DMA\n"}
        overrides = patch.dict(load_oem.__globals__, {
            "OEM_MANIFEST": digest(self.manifest),
            "REPLAY_DIGESTS": {name: digest(data) for name, data in self.replay.items()},
        })
        overrides.start()
        self.addCleanup(overrides.stop)
        self.before = self.fixture("official-control")
        self.after = self.fixture("official-hibernate-dma-control")

    def fixture(self, profile):
        root = self.root / profile
        root.mkdir()
        files = {
            "control.sha": b"a" * 40 + b"\n",
            "sync.ok": b"a" * 40 + b"\n",
            "build-profile.txt": profile.encode() + b"\n",
            "resolved.xml": self.manifest,
            "Image.sha256": ("b" * 64 + "  /runner" + TOOL["OEM_IMAGE"] + "\n").encode(),
            "final.config": CONFIG + (b"CONFIG_ARCH_HAS_BATCHED_DMA_SYNC=y\n" if "dma" in profile else b""),
            "Module.symvers": SYMVERS,
            "Module.symvers.sha256": f"{digest(SYMVERS)}  Module.symvers\n".encode(),
            "modules.load": b"alpha.ko\n",
        }
        for name, data in self.replay.items():
            if name in profile:
                files[f"{name}-transplant-blobs.tsv"] = data
        for name, data in files.items():
            (root / name).write_bytes(data)
        return root

    def test_combined_and_independent_match(self):
        for candidate in (self.after, self.fixture("official-dma-control"),
                          self.fixture("official-hibernate-control")):
            with self.subTest(candidate=candidate.name):
                report, status = compare_oem(load_oem(self.before), load_oem(candidate))
                self.assertEqual(status, 0)
                self.assertEqual(set(report["comparisons"].values()), {"match"})
                self.assertFalse(report["artifact_zip_digests_verified"])
                self.assertEqual(report["export_rows"], {"left": 1, "right": 1})

    def test_unexpected_module_load_and_config_are_reported(self):
        (self.after / "modules.load").write_bytes(b"beta.ko\n")
        with (self.after / "final.config").open("ab") as f:
            f.write(b"CONFIG_UNRELATED=y\n")
        report, status = compare_oem(load_oem(self.before), load_oem(self.after))
        self.assertEqual(status, 1)
        self.assertEqual(report["comparisons"]["config_except_expected_dma_option"], "different")
        self.assertEqual(report["comparisons"]["modules_load_bytes"], "different")

    def test_tampered_replay_or_export_digest_is_rejected(self):
        replay = self.after / "dma-transplant-blobs.tsv"
        replay.write_bytes(b"changed\n")
        with self.assertRaisesRegex(ValueError, "unexpected dma replay digest"):
            load_oem(self.after)
        replay.write_bytes(self.replay["dma"])
        (self.after / "Module.symvers").write_bytes(b"changed\n")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            load_oem(self.after)

    def test_duplicate_dma_and_wrong_dist_are_rejected(self):
        with (self.after / "final.config").open("ab") as f:
            f.write(b"CONFIG_ARCH_HAS_BATCHED_DMA_SYNC=y\n")
        with self.assertRaisesRegex(ValueError, "invalid DMA declaration"):
            load_oem(self.after)
        image = self.after / "Image.sha256"
        image.write_text(image.read_text().replace("/dist/", "/dist16k/"))
        with self.assertRaisesRegex(ValueError, "not from the 4K"):
            load_oem(self.after)

    def test_wrong_manifest_or_unpaired_sync_is_rejected(self):
        (self.after / "resolved.xml").write_bytes(b"<other/>")
        with self.assertRaisesRegex(ValueError, "not the pinned official"):
            load_oem(self.after)
        (self.after / "sync.ok").write_text("b" * 40 + "\n")
        with self.assertRaisesRegex(ValueError, "unpaired control"):
            load_oem(self.after)
