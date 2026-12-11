from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.evaluation.sta import measure, timing_ports


class TestOpenSTA(unittest.TestCase):
    def test_timing_ports_prefers_metadata_and_ignores_comments(self):
        rtl = "/* always @(posedge other) */ always_ff @(posedge clk or negedge rn) q <= d;"
        self.assertEqual(timing_ports(rtl, {}), ("clk", "rn"))
        self.assertEqual(timing_ports(rtl, {"clock": "clk", "reset": "reset_pin"}), ("clk", "reset_pin"))
        with self.assertRaisesRegex(ValueError, "Multiple RTL clocks"):
            timing_ports(rtl + "always @(posedge other) r <= d;", {})

    def test_max_of_reported_paths_and_parse_failure(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            netlist = folder / "mapped.v"
            netlist.write_text("module top(input clk, output q);\n  wire signed x;\nendmodule")
            log = folder / "timing.log"
            output = ("OpenSTA 2.0.17\nRTL_DELAY_NS input_to_output 0.12\n"
                      "RTL_DELAY_NS register_to_register 0.45\n")
            with patch.dict("os.environ", {"OPENSTA_BIN": "sta"}):
                with patch("src.evaluation.sta.subprocess.run", return_value=CompletedProcess([], 0, output, "")):
                    result = measure(netlist, folder/"cell.lib", "top", "clk", None, log)
                self.assertEqual(result["real_delay_ns"], 0.45)
                self.assertEqual(result["real_delay_tool_version"], "2.0.17")
                self.assertIn("wire x;", netlist.read_text())
                self.assertIn("register_to_register", log.read_text())
                with patch("src.evaluation.sta.subprocess.run",
                           return_value=CompletedProcess([], 0, output, "Error: malformed netlist")):
                    result = measure(netlist, folder/"cell.lib", "top", "clk", None, log)
                self.assertIsNone(result["real_delay_ns"])
                self.assertEqual(result["real_delay_status"], "error")
