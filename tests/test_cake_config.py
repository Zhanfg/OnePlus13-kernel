import pathlib
import runpy
import unittest


TOOLS = runpy.run_path(pathlib.Path(__file__).parents[1] / "scripts" / "cake-config-118.py")
overlay = TOOLS["overlay"]
verify = TOOLS["verify"]
REQUIRED = "\n".join(f"{k}={v}" for k, v in TOOLS["REQUIRED_BASE"].items()) + "\n"
STOCK = REQUIRED + 'CONFIG_NET_SCH_FQ=y\nCONFIG_DEFAULT_NET_SCH="fq"\n'
OFF = "# CONFIG_NET_SCH_CAKE is not set\n"


class CakeConfig(unittest.TestCase):
    def test_insert_only_modular_cake(self):
        changed = overlay(STOCK)
        self.assertIn("CONFIG_NET_SCH_CAKE=m\nCONFIG_NET_SCH_FQ=y", changed)
        verify(STOCK, changed)

    def test_replace_explicit_off(self):
        verify(STOCK + OFF, overlay(STOCK + OFF))

    def test_reject_already_enabled_and_duplicate(self):
        for suffix in ("CONFIG_NET_SCH_CAKE=y\n", OFF * 2):
            with self.assertRaises(ValueError):
                overlay(STOCK + suffix)

    def test_secondary_changes_are_rejected(self):
        changed = overlay(STOCK)
        for a, b in (
            ("CONFIG_NET_SCH_CAKE=m", "CONFIG_NET_SCH_CAKE=y"),
            ("CONFIG_MODULE_SIG_PROTECT=y", "CONFIG_MODULE_SIG_PROTECT=n"),
            ('CONFIG_DEFAULT_NET_SCH="fq"', 'CONFIG_DEFAULT_NET_SCH="cake"'),
        ):
            with self.assertRaises(ValueError):
                verify(STOCK, changed.replace(a, b))

    def test_both_arms_must_keep_base_hardening(self):
        wrong = STOCK.replace("CONFIG_MODVERSIONS=y", "CONFIG_MODVERSIONS=n")
        with self.assertRaises(ValueError):
            verify(wrong, overlay(wrong))
