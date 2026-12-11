import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.optimization.v4_engine import describe_graph, renamed_start, select


class TestV4(unittest.TestCase):
    def test_register_transfer_and_internal_alias(self):
        data = [2, 3, 4, 5]
        mid = [6, 7, 8, 9]
        out = [10, 11, 12, 13]

        def ff(d, q):
            return dict(type="$dff", connections={"D": d,"Q": q,"CLK":[14]},
                        port_directions={"D":"input","Q":"output","CLK":"input"})

        module = {
            "ports":{"in_data":{"direction":"input","bits":data},
                     "out_data":{"direction":"output","bits":out}},
            "netnames":{name:{"bits":bits} for name,bits in [
                ("in_data",data),("mid",mid),("out_data",out),("result",out),
            ]},
            "cells":{"capture":ff(data,mid),"publish":ff(mid,out)},
        }
        facts = describe_graph(module)
        self.assertEqual(facts["transfer_edges"],
                         [["in_data","mid",4],["mid","out_data",4]])
        self.assertEqual(facts["register_banks"], [["$dff",8,["mid","out_data"]]])
        self.assertEqual(facts["internal_names"], ["mid","result"])

    def test_frontend_renames_complete_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gold = root/"gold.v"
            text = "module m(input a, output ab); wire b=a; assign ab=b; endmodule"
            gold.write_text(text)
            with patch("src.optimization.v4_engine.Optimizer.profile",return_value={"internal_names":["b"]}):
                renamed = renamed_start(gold, "m", "unused", root).read_text()
            self.assertIn("wire probe_wire_0=a;",renamed)
            self.assertIn("assign ab=probe_wire_0;",renamed)
            self.assertEqual(gold.read_text(), text)

    def test_counterexample_repair_without_parking_search(self):
        golden = {"area":100}
        failed = {"candidate_path":"first.v","verify":{"error_type":"not_equivalent"}}
        feedback = {}
        self.assertIs(select([{},failed],golden,feedback),failed)
        self.assertEqual(feedback["route"],"repair")
        prior_repair = {**failed,"route":"repair","parent_path":"first.v"}
        self.assertIs(select([{},failed,prior_repair],golden,feedback),golden)
        self.assertEqual(feedback["route"],"explore")
