import pathlib
import runpy
import unittest


TOOLS = runpy.run_path(pathlib.Path(__file__).parents[1] / "scripts/tmpfs-acl-config-118.py")
OVERLAY, VERIFY = TOOLS["overlay"], TOOLS["verify"]
BASE = "".join(f"{name}={value}\n" for name, value in TOOLS["REQUIRED"].items())
ON = "CONFIG_TMPFS_POSIX_ACL=y\nCONFIG_TMPFS_XATTR=y\n"
OFF = "# CONFIG_TMPFS_POSIX_ACL is not set\n# CONFIG_TMPFS_XATTR is not set\n"


class TmpfsAclConfigTests(unittest.TestCase):
    def test_single_source_flag_and_selected_xattr(self):
        out = OVERLAY(BASE)
        self.assertEqual(out, BASE.replace("CONFIG_TMPFS=y\n", "CONFIG_TMPFS=y\nCONFIG_TMPFS_POSIX_ACL=y\n"))
        VERIFY(BASE + OFF, BASE + ON)

    def test_rejects_non_stock_raw_source(self):
        for text in (BASE + OFF, BASE.replace("CONFIG_TMPFS=y", "CONFIG_TMPFS=n"), BASE + "CONFIG_TMPFS=y\n"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    OVERLAY(text)

    def test_requires_both_flags_and_baseline_acl_support(self):
        for stock, candidate in (
            (BASE, BASE + "CONFIG_TMPFS_POSIX_ACL=y\n"),
            (BASE.replace("CONFIG_FS_POSIX_ACL=y", "CONFIG_FS_POSIX_ACL=n"), BASE + ON),
            (BASE + ON, BASE + ON),
        ):
            with self.assertRaises(ValueError):
                VERIFY(stock, candidate)

    def test_rejects_selinux_signing_or_unrelated_options(self):
        for candidate in (
            (BASE + ON).replace("CONFIG_SECURITY_SELINUX=y", "CONFIG_SECURITY_SELINUX=n"),
            (BASE + ON).replace("CONFIG_MODULE_SIG_PROTECT=y", "CONFIG_MODULE_SIG_PROTECT=n"),
            BASE + ON + "CONFIG_TMPFS_INODE64=y\n",
        ):
            with self.assertRaises(ValueError):
                VERIFY(BASE, candidate)
