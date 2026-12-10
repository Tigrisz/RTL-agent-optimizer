import tempfile
import unittest
from pathlib import Path

from src.optimization import v3_engine as v3
from src.optimization.pipeline import valid_chains, generate
from src.optimization.controller_adapter import _session


class TestV3(unittest.TestCase):
    def test_register_chain(self):
        m = {"ports": {"en": {"bits":[2],"direction":"input"},
                       "ok":{"bits":[4],"direction":"output"}},
             "cells": {str(i): {"type":"$adff","connections":{"D":[i],"Q":[i+1]},
                                "port_directions":{"Q":"output","D":"input"}} for i in [2,3]},
             "netnames":{}}
        self.assertEqual(valid_chains(m), [("en","ok",2)])
        self.assertEqual(v3.graph_features(m)["register_bits"],2)
        self.assertFalse(list(generate("",{"valid_chains":[]})))

    def test_short_budget(self):
        p = {"cells":{"$add":3}, "valid_chains":[("en","done",3)],
             "ports":{k:{"width":w,"direction":"output" if k in ("done","z") else "input"}
                      for k,w in zip("ck rn en x y done z".split(), [1,1,1,24,24,1,25])}}
        src = ("module m(input ck,rn,en,input [23:0] x,y,output reg done,output [24:0] z);"
               "always @(posedge ck or negedge rn) begin end endmodule")
        tag, _, rtl = next(generate(src,p))
        self.assertEqual(tag, "sum-tree-4")
        self.assertIn("done <= vp[1]",rtl)
        self.assertNotIn("$bits",rtl)

    def test_parent_selection(self):
        base = {"area":100}
        candidate = {"area":60, "delay":20,"timing_met":False}
        fb = {}
        self.assertIs(v3.select([{}, {}, candidate], base, fb),candidate)
        self.assertEqual(fb["route"],"depth")
        candidate["same_mapping"] = True
        self.assertIs(v3.select([{}, {}, candidate], base, fb),base)

    def test_report(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/"log"
            f.write_text("Longest topological path (length=1):\n 0: a\n 1: b (via x)\n\n"
                         " 5 12.5 DFF_X1\n of which used for sequential elements: 12.5 (50.0%)\n")
            row = {"report_path":str(f),"area":25,"delay":1}
            self.assertEqual(v3.report_features(row)["path_ends"],["a","b"])
            self.assertEqual(v3.report_features(row)["sequential_area_pct"],50)
            self.assertTrue(v3.fingerprint(row))
            self.assertNotEqual(v3.fingerprint(row),v3.fingerprint(dict(row,area=26)))

    def test_adapter(self):
        self.assertIsInstance(_session(".", "yosys", True, "v3"),v3.Optimizer)
        self.assertNotIsInstance(_session(".", "yosys", True, "v2"),v3.Optimizer)
