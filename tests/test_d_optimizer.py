import tempfile, unittest, json
from pathlib import Path
from src.optimization.v2_engine import Optimizer, digest, RULES
from src.optimization.rule_rewriter import generate
from src.optimization.experiment import pareto,gain,token_count
# Synthetic snippets test Python behavior only; never performance benchmark cases.
RTL='module unit(input a,input b,output y); assign y=a & b; endmodule'
class TestD(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(len(RULES),24)
        self.assertEqual(list(generate('module m; assign y=a?b:b; endmodule'))[0][0],'R11')
        r=list(generate('module m(input [7:0] a,input b,output [7:0] y); assign y=a+b; endmodule'))
        self.assertEqual(len(r),2); self.assertIn('assign y[3:2]',r[0][2])
    def test_mock_client_and_duplicates(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'gold.v'; p.write_text(RTL)
            def fake(prompt,**kw): return {'rtl':RTL.replace('a & b','b & a'),'strategy':'test'}, {'total_tokens':11}
            o=Optimizer(Path(t)/'out',yosys='__missing_yosys__',client=fake)
            fb={'top':'unit','run_id':'test'}; a=o.optimize(p,fb); b=o.optimize(p,fb)
            self.assertEqual(a['status'],'success'); self.assertEqual(a['verification_status'],'not_run'); self.assertEqual(b['error_type'],'duplicate'); self.assertEqual(p.read_text(),RTL); self.assertEqual(a['usage']['total_tokens'],11)
    def test_no_llm(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'gold.v'; p.write_text(RTL); o=Optimizer(Path(t)/'out',yosys='__missing_yosys__',enable_llm=False)
            self.assertEqual(o.optimize(p)['error_type'],'no_rule_candidate')
    def test_score(self):
        a={'area':100,'delay':10}; b={'area':80,'delay':9,'status':'success'}
        self.assertAlmostEqual(gain(a,b),.13); self.assertEqual(pareto([a,b]),[b]); self.assertIsNone(token_count({})); self.assertEqual(token_count({'prompt_tokens':2,'completion_tokens':3}),5)
if __name__=='__main__': unittest.main()
