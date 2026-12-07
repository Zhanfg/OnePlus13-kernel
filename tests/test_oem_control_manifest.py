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

    def test_prefeature_control_only_swaps_common_pin(self):
        common = "kernel_platform/common"
        enabled = projects("oem-container-pinned.xml")
        control = projects("oem-prefeature-kmi-control-pinned.xml")
        self.assertEqual(len(enabled), len(control))
        self.assertEqual(len(control), 35)
        expected = ET.fromstring(enabled.pop(common))
        actual = ET.fromstring(control.pop(common))
        expected.set("revision", "4cc9342f30eafc53e2c94ff101834e3562f53fcd")
        expected.set("upstream", "refs/heads/experiment/prefeature-kmi-control")
        self.assertEqual(ET.tostring(expected), ET.tostring(actual))
        self.assertEqual(enabled, control)
        self.assertEqual((ROOT / "configs/prefeature-kmi-control.required").read_text().splitlines(),
                         ["CONFIG_ARM64_4K_PAGES=y", "# CONFIG_PID_NS is not set",
                          "CONFIG_SECURITY_SELINUX=y", "CONFIG_SECURITY_SAFESETID=y",
                          "CONFIG_MODULE_SIG=y", "CONFIG_MODULE_SIG_PROTECT=y",
                          "CONFIG_MODVERSIONS=y"])

    def test_namespace_control_only_swaps_common_pin(self):
        common = "kernel_platform/common"
        baseline = projects("oem-prefeature-kmi-control-pinned.xml")
        control = projects("oem-namespace-ipc-kmi-control-pinned.xml")
        self.assertEqual(len(control), 35)
        expected = ET.fromstring(baseline.pop(common))
        actual = ET.fromstring(control.pop(common))
        expected.set("revision", "a63fdace31029c818dbf9e9ea4c07ee2b09801cd")
        expected.set("upstream", "refs/heads/experiment/namespace-ipc-kmi-control")
        self.assertEqual(ET.tostring(expected), ET.tostring(actual))
        self.assertEqual(baseline, control)
        base_flags = set((ROOT / "configs/prefeature-kmi-control.required").read_text().splitlines())
        new_flags = set((ROOT / "configs/namespace-ipc-kmi-control.required").read_text().splitlines())
        self.assertEqual(base_flags - new_flags, {"# CONFIG_PID_NS is not set"})
        self.assertIn("CONFIG_PID_NS=y", new_flags)
        self.assertIn("# CONFIG_VIRTIO_NET is not set", new_flags)

    def test_subdivision_controls_keep_other_project_pins_and_protections(self):
        for profile, sha in (('userns-kmi-control', '13e3a3e1b4df998477ba6bcd37c13337e2d269fc'), ('ipc-pid-kmi-control', '3f0fbc6602d022e0edcdbec8297a8ad37c29bef6')):
            with self.subTest(profile=profile):
                common = "kernel_platform/common"
                before = projects("oem-prefeature-kmi-control-pinned.xml")
                after = projects(f"oem-{profile}-pinned.xml")
                self.assertEqual(len(after), 35)
                common_expected = ET.fromstring(before.pop(common))
                common_actual = ET.fromstring(after.pop(common))
                common_expected.set("upstream", f"refs/heads/experiment/{profile}")
                common_expected.set("revision", sha)
                self.assertEqual(ET.tostring(common_expected), ET.tostring(common_actual))
                self.assertEqual(before, after)
                flags = set((ROOT / f"configs/{profile}.required").read_text().splitlines())
                self.assertTrue({"CONFIG_MODVERSIONS=y", "CONFIG_MODULE_SIG=y",
                                  "CONFIG_MODULE_SIG_PROTECT=y", "CONFIG_SECURITY_SELINUX=y",
                                  "CONFIG_SECURITY_SAFESETID=y"} <= flags)
                if profile == "userns-kmi-control":
                    self.assertTrue({"CONFIG_USER_NS=y", "# CONFIG_PID_NS is not set"} <= flags)
                else:
                    self.assertTrue({"# CONFIG_USER_NS is not set", "CONFIG_PID_NS=y",
                                      "CONFIG_IPC_NS=y"} <= flags)

    def test_pid_and_ipc_controls_keep_other_project_pins_and_gate_pid(self):
        for profile, sha in (('pid-only-kmi-control', '50577d9dcf293369aceb052aa9ca3ff77ed2ddef'), ('ipc-checkpoint-kmi-control', '64acaa2f619567b52169c368414b40f575c3b679')):
            with self.subTest(profile=profile):
                common = "kernel_platform/common"
                before = projects("oem-prefeature-kmi-control-pinned.xml")
                after = projects(f"oem-{profile}-pinned.xml")
                self.assertEqual(len(after), 35)
                common_expected = ET.fromstring(before.pop(common))
                common_actual = ET.fromstring(after.pop(common))
                common_expected.set("upstream", f"refs/heads/experiment/{profile}")
                common_expected.set("revision", sha)
                self.assertEqual(ET.tostring(common_expected), ET.tostring(common_actual))
                self.assertEqual(before, after)
                flags = set((ROOT / f"configs/{profile}.required").read_text().splitlines())
                protected = {"CONFIG_MODVERSIONS=y", "CONFIG_MODULE_SIG=y",
                             "CONFIG_MODULE_SIG_PROTECT=y", "CONFIG_SECURITY_SELINUX=y",
                             "CONFIG_SECURITY_SAFESETID=y", "# CONFIG_USER_NS is not set"}
                self.assertTrue(protected <= flags)
                if profile == "pid-only-kmi-control":
                    self.assertTrue({"CONFIG_PID_NS=y", "# CONFIG_SYSVIPC is not set",
                                      "# CONFIG_CHECKPOINT_RESTORE is not set"} <= flags)
                else:
                    self.assertTrue({"# CONFIG_PID_NS is not set", "CONFIG_SYSVIPC=y",
                                      "CONFIG_CHECKPOINT_RESTORE=y"} <= flags)

    def test_sysvipc_controls_keep_other_project_pins_and_security_requirements(self):
        for profile, sha in (('sysvipc-only-kmi-control', '5e2f53a96a0c34825e1762e1bd67769af0206e5f'), ('full-no-sysvipc-kmi-control', '9cd1708731b5fa0437d7c308399c9c4584c1af87')):
            with self.subTest(profile=profile):
                common = "kernel_platform/common"
                baseline = projects("oem-prefeature-kmi-control-pinned.xml")
                control = projects(f"oem-{profile}-pinned.xml")
                self.assertEqual(len(control), 35)
                expected = ET.fromstring(baseline.pop(common))
                actual = ET.fromstring(control.pop(common))
                expected.set("upstream", f"refs/heads/experiment/{profile}")
                expected.set("revision", sha)
                self.assertEqual(ET.tostring(expected), ET.tostring(actual))
                self.assertEqual(baseline, control)
                flags = set((ROOT / f"configs/{profile}.required").read_text().splitlines())
                baseline_flags = set((ROOT / "configs/prefeature-kmi-control.required").read_text().splitlines())
                if profile == "sysvipc-only-kmi-control":
                    self.assertTrue(baseline_flags | {"CONFIG_SYSVIPC=y"} <= flags)
                    self.assertIn("# CONFIG_POSIX_MQUEUE is not set", flags)
                else:
                    feature_flags = set((ROOT / "configs/container-vm.required").read_text().splitlines())
                    self.assertEqual(feature_flags - flags, {"CONFIG_SYSVIPC=y"})
                    self.assertEqual(baseline_flags - flags, {"# CONFIG_PID_NS is not set"})
                    self.assertIn("# CONFIG_SYSVIPC is not set", flags)

    def test_residual_crc_controls_keep_other_project_pins_and_protections(self):
        for profile, sha in (('bridge-netfilter-kmi-control', '34370270fd9a90cdf11dcf4797685719967a5047'), ('cgroup-kmi-control', '681ae88a8b7c83111412019535ff2ce1415e4ed2')):
            with self.subTest(profile=profile):
                common = "kernel_platform/common"
                baseline = projects("oem-prefeature-kmi-control-pinned.xml")
                control = projects(f"oem-{profile}-pinned.xml")
                self.assertEqual(len(control), 35)
                expected = ET.fromstring(baseline.pop(common))
                actual = ET.fromstring(control.pop(common))
                expected.set("upstream", f"refs/heads/experiment/{profile}")
                expected.set("revision", sha)
                self.assertEqual(ET.tostring(expected), ET.tostring(actual))
                self.assertEqual(baseline, control)
                flags = set((ROOT / f"configs/{profile}.required").read_text().splitlines())
                pre = set((ROOT / "configs/prefeature-kmi-control.required").read_text().splitlines())
                self.assertTrue(pre | {"# CONFIG_SYSVIPC is not set"} <= flags)
                if profile == "bridge-netfilter-kmi-control":
                    self.assertTrue({"CONFIG_BRIDGE_NETFILTER=y", "# CONFIG_CGROUP_DEVICE is not set"} <= flags)
                else:
                    self.assertTrue({"# CONFIG_BRIDGE_NETFILTER is not set", "CONFIG_CGROUP_DEVICE=y",
                                      "CONFIG_CGROUP_PIDS=y"} <= flags)

    def test_remaining_features_changes_only_common_pin_and_named_toggles(self):
        common = "kernel_platform/common"
        baseline = projects("oem-prefeature-kmi-control-pinned.xml")
        control = projects("oem-remaining-features-kmi-control-pinned.xml")
        self.assertEqual(len(control), 35)
        expected = ET.fromstring(baseline.pop(common))
        actual = ET.fromstring(control.pop(common))
        expected.set("upstream", "refs/heads/experiment/remaining-features-kmi-control")
        expected.set("revision", "3713914e5a8203d53b93ad3046daa7d63b215dd4")
        self.assertEqual(ET.tostring(expected), ET.tostring(actual))
        self.assertEqual(baseline, control)
        flags = set((ROOT / "configs/remaining-features-kmi-control.required").read_text().splitlines())
        full = set((ROOT / "configs/full-no-sysvipc-kmi-control.required").read_text().splitlines())
        excluded = ["BRIDGE_NETFILTER", "CGROUP_PIDS", "CGROUP_DEVICE"]
        self.assertEqual(full - flags, {f"CONFIG_{k}=y" for k in excluded})
        self.assertEqual(flags - full, {f"# CONFIG_{k} is not set" for k in excluded})
