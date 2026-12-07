"""Keep active lock and GitHub manifests off the obsolete source URL."""

from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


class CharonSourcePinTests(unittest.TestCase):
    def test_active_lock_uses_canonical_source_url(self):
        lock = (ROOT / "upstream.lock").read_text().splitlines()
        repo = [line for line in lock if line.startswith("CANDIDATE_REPO=")]
        self.assertEqual(repo, ["CANDIDATE_REPO=https://github.com/Zhanfg/Charon.git"])

    def test_fusion_remotes_use_the_canonical_source_project(self):
        checked = 0
        for path in (ROOT / "manifests").glob("*.xml"):
            for project in ET.parse(path).getroot().findall("project"):
                if project.get("remote") == "fusion":
                    with self.subTest(path=path.name):
                        self.assertEqual(project.get("name"), "Charon")
                        self.assertRegex(project.get("revision", ""), r"^[0-9a-f]{40}$")
                    checked += 1
        self.assertGreater(checked, 0)
