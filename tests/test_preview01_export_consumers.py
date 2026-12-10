import runpy
import subprocess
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

class TestStockPairTrace(unittest.TestCase):
    H="__tracepoint_android_vh_mm_get_zone_mark"
    I="__traceiter_android_vh_mm_get_zone_mark"
    CRC="0xb74f2db0"
    def setup_pair(self, hook=None):
        fname="modules/oplus_bsp_zram_opt.ko"
        record={"info":{"name":["oplus_bsp_zram_opt"]},"modversions":{self.H:self.CRC}}
        stock={"partitions":{p:{"modules":{fname:record}} for p in ("vendor_boot","vendor_dlkm")}}
        linked={"old":v(),"optional":v(),self.H:v(hook or self.CRC),self.I:v(D),"unrelated":v()}
        report=T({"old":v()},linked,{"f.ko":m({"optional":C})})
        return report,linked,stock
    def test_measured_stock_hook_and_companion_do_not_waive_unrelated_export(self):
        r, linked, stock = self.setup_pair()
        M["explain_stock_pair"](r, linked,stock,{})
        got=r["added_export_trace"]
        self.assertEqual(got[self.H]["status"],"stock_tracepoint_crc_exact")
        self.assertEqual(len(got[self.H]["stock_pair_evidence"]["stock_consumers"]),2)
        self.assertEqual(got[self.I]["status"],"generated_kleaf_traceiter_companion")
        self.assertEqual(got["optional"]["status"],"traced_linked_vmlinux_crc")
        self.assertEqual(got["unrelated"]["status"],"needs_explanation")
        self.assertFalse(r["flashable"])
    def test_same_run_different_hook_crc_rejected(self):
        r, linked, stock = self.setup_pair(D)
        with self.assertRaisesRegex(ValueError,"same-run stock ABI"):
            M["explain_stock_pair"](r,linked,stock,{})
    def test_pair_must_be_new_rows(self):
        r, linked, stock = self.setup_pair()
        r["added_export_trace"].pop(self.I)
        with self.assertRaisesRegex(ValueError,"exact distinct new"):
            M["explain_stock_pair"](r,linked,stock,{})

class TestKmodExportIntake(unittest.TestCase):
    def invoke(self, flag, sections=b"", err=b"", flags=1, section_error=b""):
        calls=[]
        def run(args, **kw):
            calls.append(args[0])
            if args[0]=="modprobe":
                return subprocess.CompletedProcess(args,flags,b"",err)
            return subprocess.CompletedProcess(args,0,sections,section_error)
        return M["query_kmod"](flag,Path("m.ko"),run),calls

    def test_exportless_regular_module(self):
        elf=b" [37] .symtab TXT\n [38] .strtab TXT\n [39] __versions TXT\n"
        data,calls=self.invoke("--show-exports",elf,err=b"modprobe: sample: No data available")
        self.assertEqual((data,calls),(b"",["modprobe","readelf"]))

    def test_missing_export_data_is_not_blanket_success(self):
        elf=b" [37] .symtab TXT\n [38] .strtab TXT\n [39] __versions TXT\n"
        for flag,extra,err in (("--show-exports",b" [1] __ksymtab_gpl TXT\n",b": No data available"),
                               ("--show-exports",b" [1] ___kcrctab_gpl+f TXT\n",b": No data available"),
                               ("--show-modversions",b"",b": No data available"),
                               ("--show-exports",b"",b": Permission denied")):
            with self.subTest(flag=flag,extra=extra,err=err), self.assertRaises(subprocess.CalledProcessError):
                self.invoke(flag,elf+extra,err=err)
        with self.assertRaises(subprocess.CalledProcessError):
            self.invoke("--show-exports",elf,err=b": No data available",section_error=b"bad section")
