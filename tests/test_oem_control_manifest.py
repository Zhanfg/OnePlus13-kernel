import pathlib
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]


def projects(filename):
    manifest = ET.parse(ROOT / "manifests" / filename).getroot()
    return {p.attrib["path"]: ET.tostring(p) for p in manifest.findall("project")}


class OemControlManifestTest(unittest.TestCase):
    def test_only_common_source_changes(self):
        candidate = projects("oem-container-pinned.xml")
        control = projects("oem-official-control-pinned.xml")
        self.assertEqual(len(candidate), 35)
        self.assertEqual(len(control), 35)
        common = "kernel_platform/common"
        candidate_entry = ET.fromstring(candidate.pop(common))
        control_entry = ET.fromstring(control.pop(common))
        self.assertEqual(candidate, control)
        self.assertEqual(candidate_entry.get("remote"), "fusion")
        self.assertEqual(control_entry.get("remote"), "origin")
        self.assertEqual(control_entry.get("name"), "android_kernel_common_oneplus_sm8750")
        self.assertEqual(control_entry.get("revision"), "e1b346b6b4f4096eb342ae3684838a942fd6f6c4")
        self.assertEqual(ET.tostring(candidate_entry[0]), ET.tostring(control_entry[0]))
