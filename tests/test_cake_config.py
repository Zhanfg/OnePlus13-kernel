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

class PieConfig(unittest.TestCase):
    stock = STOCK + "CONFIG_NET_SCH_INGRESS=y\n"

    def test_pie_is_independent_of_cake_and_fq_pie(self):
        changed = overlay(self.stock, "pie")
        self.assertIn("CONFIG_NET_SCH_PIE=m\nCONFIG_NET_SCH_INGRESS=y", changed)
        self.assertNotIn("CONFIG_NET_SCH_CAKE", changed)
        verify(self.stock, changed + "# CONFIG_NET_SCH_FQ_PIE is not set\n", "pie")
        for extra in ("CONFIG_NET_SCH_FQ_PIE=m\n", "CONFIG_NET_SCH_CAKE=m\n"):
            with self.assertRaises(ValueError):
                verify(self.stock, changed + extra, "pie")

    def test_pie_replace_exact_off_and_reject_wrong_anchor(self):
        stock = self.stock + "# CONFIG_NET_SCH_PIE is not set\n"
        verify(stock, overlay(stock, "pie"), "pie")
        with self.assertRaises(ValueError):
            overlay(STOCK, "pie")

    def test_pie_must_stay_modular_and_preserve_signing(self):
        changed = overlay(self.stock, "pie")
        for a, b in (
            ("CONFIG_NET_SCH_PIE=m", "CONFIG_NET_SCH_PIE=y"),
            ("CONFIG_MODULE_SIG_ALL=y", "CONFIG_MODULE_SIG_ALL=n"),
        ):
            with self.assertRaises(ValueError):
                verify(self.stock, changed.replace(a, b), "pie")
