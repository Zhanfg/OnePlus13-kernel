import runpy
import unittest
from pathlib import Path

M=runpy.run_path(str(Path(__file__).parents[1]/"scripts/trace-preview01-export-consumers.py"))
T=M["trace"]
C="0xaaaabbbb"
D="0xccccdddd"
def v(crc=C,owner="vmlinux"):
    return {"crc":crc,"owner":owner,"namespace":"","export":"EXPORT_SYMBOL_GPL"}
def m(required=None,provided=None):
    return {"required":required or {},"provided":provided or {}}

class TestExportTrace(unittest.TestCase):
    def test_exact_trace_and_peer(self):
        r=T({"old":v()},{"old":v(),"extra":v()},{"foo.ko":m({"extra":C,"helper":D}),"bar.ko":m(provided={"helper":D})})
        self.assertEqual(r["added_export_trace"]["extra"]["exact_optional_imports"],["foo.ko"])
        self.assertEqual(r["unresolved_module_imports"],[])
        self.assertFalse(r["flashable"])
    def test_mismatch_and_unexplained(self):
        r=T({"old":v()},{"old":v(D),"extra":v(),"no_consumer":v()}, {"foo.ko":m({"extra":D,"missing":C})})
        self.assertEqual({x["issue"] for x in r["unresolved_module_imports"]},{"crc_mismatch","not_in_supplied_provider_set"})
        self.assertEqual(len(r["existing_export_differences"]),1)
        self.assertTrue(all(x["status"]=="needs_explanation" for x in r["added_export_trace"].values()))
    def test_reject_shadow_or_ambiguous_provider(self):
        r=T({"old":v()},{"old":v(),"extra":v()},
            {"foo.ko":m({"extra":C,"other":D}),"bar.ko":m(provided={"extra":C,"other":D}),"qux.ko":m(provided={"other":D})})
        self.assertEqual({x["issue"] for x in r["unresolved_module_imports"]},
                         {"ambiguous_kernel_and_optional_provider","ambiguous_optional_providers"})
