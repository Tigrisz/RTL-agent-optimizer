import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.optimization import v31_engine as engine
from src.optimization.compare_chain import variants


class TestV31(unittest.TestCase):
    def test_seed_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rtl = root/"a.v"
            rtl.write_bytes(b"source")
            item = dict(accepted=True, rtl="a.v", rtl_sha256=hashlib.sha256(b"source").hexdigest(),
                        evaluate=dict(area=2,delay=1))
            evidence = dict(source_commit="abc",results=[dict(case="design",attempts=[item])])
            (root/"recheck.json").write_text(json.dumps(evidence))
            self.assertEqual(engine.seeds([root],"abc","design")[0][-1], "source")
            self.assertFalse(engine.seeds([root],"abc","other"))
            with self.assertRaises(ValueError):
                engine.seeds([root],"def","design")
            rtl.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                engine.seeds([root],"abc","design")

    def test_repair_and_recovery(self):
        err = dict(error_type="not_equivalent",error_log="gold_y=7(0x7), gate_y=5(0x5), in_a=2(0x2)")
        self.assertEqual(engine.diagnosis(err)["failures"],[("y","0x2")])
        failed = dict(route="explore",candidate_path="bad.v",verify=err,equivalent=False)
        fb = {}
        self.assertIs(engine.select([failed], {}, fb), failed)
        self.assertEqual(fb["route"],"repair")
        engine.select([failed,dict(failed,route="repair")], {}, fb)
        self.assertEqual(fb["route"],"explore")

    def test_generated_comparison(self):
        src = "assign a = ((9'($unsigned(b))) < (x));\nassign c = ((9'($unsigned(b))) < (y));"
        _,_,rtl = next(variants(src,["split-1"],[2]))
        self.assertTrue(rtl.startswith(src.splitlines()[0]))
        self.assertIn("y[7:3]",rtl)
        self.assertIn("y[2:0]>b[2:0]",rtl)

    def test_seed_route(self):
        fb = dict(seed=(1,2,"location","candidate"))
        base = dict(area=5)
        self.assertIs(engine.select([],base,fb),base)
        self.assertEqual(fb["route"],"inherit")
        self.assertEqual(next(engine.Optimizer(".").transforms("",{},fb))[2],"candidate")

    def test_output_reset_retained(self):
        rtl = """reg [7:0] sum_0_0;
reg [7:0] sum_1_0;
always @(posedge clk or negedge rst) begin
  if (!rst) begin
    sum_0_0 <= 0;
    sum_1_0 <= 0;
  end else begin
    sum_0_0 <= a+b;
    if (valid) sum_1_0 <= sum_0_0;
  end
end
endmodule"""
        result = engine.free_internal_data(rtl)
        self.assertNotIn("sum_0_0 <= 0",result)
        self.assertIn("sum_1_0 <= 0",result)
        self.assertEqual(result.count("sum_0_0 <= a+b"),1)

    def test_serial_tree_slices(self):
        profile = {"cells":{"$add":3}, "valid_chains":[("en","done",3)],
                   "ports":{k:{"width":w,"direction":"output" if k in ("done","z") else "input"}
                            for k,w in zip("ck rn en x y done z".split(), [1,1,1,24,24,1,25])}}
        src = ("module m(input ck,rn,en,input [23:0] x,y,output reg done,output [24:0] z);"
               "always @(posedge ck or negedge rn) begin end endmodule")
        tag,_,rtl = next(engine.Optimizer(".").transforms(src,profile,{}))
        self.assertEqual(tag,"serial-narrow-1")
        self.assertIn("x[(W3*2/3-1)-1:(W3*1/3+1)]",rtl)
        self.assertIn("sum_1_1 <= sum_0_2;",rtl)
        self.assertIn("if (vp[1]) sum_2_0",rtl)
        self.assertIn("assign z = sum_2_0;",rtl)
        self.assertNotIn("sum_0_1 <= 0;",rtl)

    def test_mixed_compare(self):
        src = "\n".join(f"assign y{i} = ((7'($unsigned(b))) < (x{i}));" for i in range(5))
        tag,_,rtl = next(engine.Optimizer(".").transforms(src,{},{}))
        self.assertEqual(tag,"cmp-final-msb")
        self.assertIn("x4[6] | (x4[5:0] > b)",rtl)
        self.assertIn("x3[5:1]",rtl)
        self.assertIn("x3[0:0]",rtl)
