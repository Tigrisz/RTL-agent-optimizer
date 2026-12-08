import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.evaluation.evaluator import _parse_stat_and_timing, _resolve_tools, evaluate

REPO_ROOT = Path(__file__).resolve().parent.parent


class EvaluatorUnitTests(unittest.TestCase):
    def test_missing_tools_returns_structured_config_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            rtl = Path(tmp) / "top.v"
            rtl.write_text("module top(input a, output y); assign y = a; endmodule\n", encoding="utf-8")
            with patch("src.evaluation.evaluator._resolve_tools",
                       return_value=(None, None, "config_error", "missing tools")):
                res = evaluate(str(rtl), {"delay_limit": 1.0, "delay_unit": "ns"})
            self.assertEqual(res["status"], "error")
            self.assertEqual(res["error_type"], "config_error")
            self.assertEqual(res["area_unit"], "um^2")
            self.assertEqual(res["delay_unit"], "ns")
            self.assertIsNone(res["area"])
            self.assertIsNone(res["delay"])
            self.assertIsNone(res["delay_ltp"])

    def test_parse_yosys_071_stat_and_abc_stime(self):
        sample_071 = """
Longest topological path in verified_accu (length=18):
    0: \\data_in [1]
    1: $abc$1092$new_n44 (via $abc$1092$blif$1092$12)
   18: $0\\data_out[9:0] [9] (via $abc$1092$blif$1092$32)
ABC: WireLoad = "none"  Gates = 76 ( 6.6 %)   Cap = 2.8 ff ( 0.4 %)   Area = 88.84 ( 98.7 %)   Delay = 386.21 ps  ( 17.1 %)
=== verified_accu ===
     120        - wires
      96   158.004 cells
      12        -   $scopeinfo
      26    69.160   DFF_X1
      58    88.844   NAND2_X1

   Chip area for module '\\verified_accu': 158.004000
     of which used for sequential elements: 69.160000 (43.77%)
"""
        parsed = _parse_stat_and_timing(sample_071)
        self.assertAlmostEqual(parsed["area"], 158.004)
        self.assertAlmostEqual(parsed["seq_area"], 69.16)
        self.assertAlmostEqual(parsed["seq_area_ratio"], 0.4377)
        self.assertEqual(parsed["delay_ltp"], 18)
        self.assertEqual(parsed["critical_path"], {"start": "data_in [1]", "end": "data_out[9:0] [9]", "length": 18})
        self.assertAlmostEqual(parsed["abc_delay_ps"], 386.21)
        self.assertAlmostEqual(parsed["delay"], 0.3862)
        self.assertEqual(parsed["cell_count"], 84)
        self.assertEqual(list(parsed["cell_area"].keys()), ["NAND2_X1", "DFF_X1"])
        self.assertAlmostEqual(parsed["cell_area"]["NAND2_X1"], 88.844)
        self.assertAlmostEqual(parsed["cell_area"]["DFF_X1"], 69.16)

    def test_parse_yosys_052_and_zero_comb_edge_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / "mini.lib"
            lib.write_text("cell(INV_X1) { area: 0.532; }\ncell(BUF_X1) { area: 0.798; }\n", encoding="utf-8")
            sample_052 = """
Longest topological path in top (length=0):
Don't call ABC as there is nothing to map.
   Number of cells:                3
     INV_X1                          2
     BUF_X1                          1

   Chip area for module '\\top': 1.862000
"""
            parsed = _parse_stat_and_timing(sample_052, str(lib))
            self.assertAlmostEqual(parsed["area"], 1.862)
            self.assertEqual(parsed["delay_ltp"], 0)
            self.assertEqual(parsed["abc_delay_ps"], 0.0)
            self.assertEqual(parsed["delay"], 0.0)
            self.assertEqual(parsed["cell_count"], 3)
            self.assertAlmostEqual(parsed["cell_area"]["INV_X1"], 1.064)
            self.assertAlmostEqual(parsed["cell_area"]["BUF_X1"], 0.798)


class EvaluatorRealYosysTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        yosys_bin, lib_file, err_type, _ = _resolve_tools()
        cls.has_tools = err_type is None and bool(yosys_bin) and bool(lib_file)

    def test_case1_and_case5_real_yosys_abc_evaluation(self):
        if not self.has_tools:
            self.skipTest("YOSYS_BIN / LIB_FILE not configured in tools.env")

        case1 = REPO_ROOT / "benchmarks" / "public" / "opti_cases" / "case1" / "rtl.v"
        case5 = REPO_ROOT / "benchmarks" / "public" / "opti_cases" / "case5" / "rtl.v"
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "eval_logs"
            res1 = evaluate(str(case1), {"top": "barrel_shifter", "delay_limit": 0.5, "delay_unit": "ns", "report_dir": str(rdir)})
            self.assertEqual(res1["status"], "success")
            self.assertEqual(res1["area_unit"], "um^2")
            self.assertEqual(res1["delay_unit"], "ns")
            self.assertGreater(res1["area"], 0.0)
            self.assertGreater(res1["delay"], 0.0)
            self.assertGreater(res1["abc_delay_ps"], 0.0)
            self.assertEqual(res1["delay_ltp"], 3)
            self.assertIsInstance(res1["critical_path"], dict)
            self.assertEqual(res1["critical_path"]["length"], 3)
            self.assertTrue(res1["timing_met"])
            self.assertTrue(res1["cell_area"])
            self.assertTrue(Path(res1["report_path"]).parent == rdir)

            # Tight limit in ps fails timing_met; ltp constraint uses delay_ltp
            res1_ps_fail = evaluate(str(case1), {"top": "barrel_shifter", "delay_limit": 50.0, "delay_unit": "ps", "report_dir": str(rdir)})
            self.assertFalse(res1_ps_fail["timing_met"])
            res1_ltp_ok = evaluate(str(case1), {"top": "barrel_shifter", "delay_limit": 3, "delay_unit": "ltp", "report_dir": str(rdir)})
            self.assertTrue(res1_ltp_ok["timing_met"])

            res5 = evaluate(str(case5), {"top": "verified_accu", "delay_limit": 1.0, "delay_unit": "ns", "report_dir": str(rdir)})
            self.assertEqual(res5["status"], "success")
            self.assertGreater(res5["area"], 0.0)
            self.assertGreater(res5["seq_area"], 0.0)
            self.assertGreater(res5["seq_area_ratio"], 0.0)
            self.assertTrue(res5["cell_area"])
            self.assertTrue(res5["timing_met"])


if __name__ == "__main__":
    unittest.main()
