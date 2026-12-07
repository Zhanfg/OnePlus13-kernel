import hashlib
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts/apply-oem-dma-control.sh"


class DmaControl(unittest.TestCase):
    def test_control_keeps_default_and_checks_selected_feature(self):
        workflow = (ROOT / ".github/workflows/oem-container.yml").read_text()
        runner = (ROOT / "scripts/build-oem-container.sh").read_text()
        self.assertIn("          - official-dma-control\n", workflow)
        self.assertIn("        default: candidate\n", workflow)
        self.assertIn('if [[ "$profile" == official-dma-control ]]; then\n'
                      '  bash "$root/scripts/apply-oem-dma-control.sh"', runner)
        self.assertIn("'CONFIG_ARCH_HAS_BATCHED_DMA_SYNC=y' >>", runner)

    def test_pinned_patch_and_source_fixtures(self):
        helper = HELPER.read_text()
        data = ROOT / "patches/oem-dma-control.blobs.tsv"
        patch = ROOT / "patches/oem-dma-batched-sync.patch"
        series = sorted((ROOT / "patches").glob("oem-dma-0*.patch"))
        self.assertEqual(len(series), 3)
        for path in (data, patch, *series):
            self.assertIn(hashlib.sha256(path.read_bytes()).hexdigest(), helper)
        by_tree = {"common": set(), "msm": set()}
        for row in data.read_text().splitlines():
            tree, path, before, after = row.split("\t")
            self.assertNotIn(path, by_tree[tree])
            self.assertRegex(before, r"^[0-9a-f]{40}$")
            self.assertRegex(after, r"^[0-9a-f]{40}$")
            self.assertNotEqual(before, after)
            by_tree[tree].add(path)
        self.assertEqual(by_tree["common"], by_tree["msm"])
        self.assertEqual(len(by_tree["common"]), 14)
        expected_paths = {line.split()[2][2:] for item in (patch, *series)
                          for line in item.read_text().splitlines()
                          if line.startswith("diff --git a/")}
        self.assertEqual(expected_paths, by_tree["msm"])
