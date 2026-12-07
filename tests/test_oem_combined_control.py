"""The combined official control retains both independent gates."""
from pathlib import Path
import re
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMBINED = "official-hibernate-dma-control"


class CombinedControl(unittest.TestCase):
    def test_profile_selects_only_intended_series(self):
        runner = (ROOT / "scripts/build-oem-container.sh").read_text()
        workflow = (ROOT / ".github/workflows/oem-container.yml").read_text()
        self.assertIn(f"          - {COMBINED}\n", workflow)
        self.assertIn("        default: candidate\n", workflow)
        selection = runner.split('profile="${2:-candidate}"\n', 1)[1].split(
            "isolated=0\n", 1
        )[0]
        outcomes = {
            COMBINED: "1 1 1",
            "official-hibernate-control": "1 1 0",
            "official-dma-control": "1 0 1",
            "official-control": "1 0 0",
            "candidate": "0 0 0",
        }
        for profile, expected in outcomes.items():
            with self.subTest(profile=profile):
                script = selection + r'printf "%s %s %s" "$official" "$hibernate" "$dma"'
                result = subprocess.run(["bash", "-eu", "-c", 'profile="$1"\n' + script,
                                         "selection", profile], capture_output=True,
                                        check=True, text=True)
                self.assertEqual(result.stdout, expected)

    def test_series_are_disjoint_and_both_gated_before_vendor_wrapper(self):
        def touched(prefix):
            return {
                name for patch in (ROOT / "patches").glob(f"oem-{prefix}-*.patch")
                for name in re.findall(r"^diff --git a/(\S+) b/", patch.read_text(), re.M)
            }
        hibernate, dma = touched("hibernate"), touched("dma")
        self.assertEqual(len(hibernate), 4)
        self.assertEqual(len(dma), 14)
        self.assertFalse(hibernate & dma)
        runner = (ROOT / "scripts/build-oem-container.sh").read_text()
        self.assertLess(runner.index("apply-oem-hibernate-control.sh"),
                        runner.index("apply-oem-dma-control.sh"))
        prebuild = runner.split("./kernel_platform/oplus/build/oplus_build_kernel.sh", 1)[0]
        self.assertIn("if (( hibernate && dma )); then", prebuild)
        for label in ("hibernate", "dma"):
            self.assertRegex(prebuild, rf"[0-9a-f]{{64}}  {label}-transplant-blobs\.tsv")
        self.assertIn("CONFIG_ARM64_4K_PAGES=y", runner)
        self.assertRegex(runner, r"if \(\( dma \)\); then\n +printf .*CONFIG_ARCH_HAS_BATCHED_DMA_SYNC=y")
