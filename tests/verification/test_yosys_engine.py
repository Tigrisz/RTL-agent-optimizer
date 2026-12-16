import unittest

from src.verification.yosys_engine import (
    build_combinational_miter_script,
    build_equivalence_script,
    build_pdr_wrapper_verilog,
    build_sequential_bmc_script,
    build_sequential_tempinduct_script,
    classify_abc_pdr_result,
    classify_tempinduct_result,
    classify_yosys_result,
    summarize_yosys_error,
)


class YosysEngineTests(unittest.TestCase):
    def test_combinational_scripts_use_double_quotes_structural_and_miter_sat(self):
        script = build_equivalence_script(
            golden="C:\\fixtures\\golden.v",
            candidate="C:\\fixtures\\candidate.v",
            top="TopModule",
        )

        self.assertIn('"C:/fixtures/golden.v"', script)
        self.assertIn('"C:/fixtures/candidate.v"', script)
        self.assertNotIn("'C:/fixtures/golden.v'", script)
        self.assertIn("equiv_make gold gate equiv", script)
        self.assertIn("equiv_struct -icells", script)
        self.assertIn("equiv_simple -undef", script)
        self.assertIn("equiv_status -assert", script)
        self.assertIn("proc; flatten; memory; opt_clean", script)

        miter_script = build_combinational_miter_script(
            golden="C:\\fixtures\\golden.v",
            candidate="C:\\fixtures\\candidate.v",
            top="TopModule",
        )
        self.assertIn("miter -equiv -flatten -make_outputs gold gate miter", miter_script)
        self.assertIn("sat -verify -prove trigger 0", miter_script)

    def test_sequential_script_runs_async2sync_and_induction(self):
        script = build_equivalence_script(
            golden="/fixtures/seq_gold.v",
            candidate="/fixtures/seq_gate.v",
            top="TopModule",
            sequential=True,
            induction_steps=6,
        )

        self.assertIn("async2sync", script)
        self.assertIn("memory", script)
        self.assertIn("equiv_make gold gate equiv", script)
        self.assertIn("equiv_simple -undef -seq 6", script)
        self.assertIn("equiv_induct -undef -seq 6", script)
        self.assertIn("equiv_status -assert", script)

    def test_sequential_bmc_script_applies_reset_polarity(self):
        script = build_sequential_bmc_script(
            golden="/fixtures/seq_gold.v",
            candidate="/fixtures/seq_gate.v",
            top="TopModule",
            steps=8,
            reset="rst_n",
            reset_active_low=True,
        )

        self.assertIn("async2sync", script)
        self.assertIn("memory", script)
        self.assertIn("-seq 8", script)
        self.assertIn("-set-at 1 in_rst_n 0 -set-at 2 in_rst_n 1", script)

    def test_real_yosys_052_equiv_status_pass_with_zero_unproven_is_success(self):
        real_log = (
            "13. Executing EQUIV_SIMPLE pass.\n"
            "Proved 40 previously unproven $equiv cells.\n"
            "14. Executing EQUIV_STATUS pass.\n"
            "Found 40 $equiv cells in equiv:\n"
            "  Of those cells 40 are proven and 0 are unproven.\n"
            "  Equivalence successfully proven!\n"
        )
        self.assertEqual(classify_yosys_result(0, real_log), ("success", True, None))

    def test_real_yosys_052_sat_pass_and_fail(self):
        sat_pass = "Solving problem...\nSAT proof finished - no model found: SUCCESS!\n"
        sat_fail = (
            "Solving problem...\n"
            "SAT proof finished - model found: FAIL!\n"
            "  \\gate_out 4 4 00000100\n"
            "  \\gold_out 36 24 00100100\n"
            "ERROR: Called with -verify and proof did fail!\n"
        )
        self.assertEqual(classify_yosys_result(0, sat_pass), ("success", True, None))
        self.assertEqual(classify_yosys_result(1, sat_fail), ("failed", False, "not_equivalent"))

    def test_unproven_and_error_classifications_keep_null_equivalence(self):
        self.assertEqual(
            classify_yosys_result(1, "ERROR: Found 8 unproven $equiv cells in 'equiv_status -assert'."),
            ("error", None, "unproven"),
        )
        self.assertEqual(
            classify_yosys_result(1, "ERROR: No matching port in gate module was found for \\out!"),
            ("error", None, "interface_mismatch"),
        )
        self.assertEqual(
            classify_yosys_result(1, "ERROR: syntax error, unexpected TOK_ENDMODULE"),
            ("error", None, "syntax_error"),
        )
        self.assertEqual(
            classify_yosys_result(1, "ERROR: Module `TopModule' not found!"),
            ("error", None, "missing_top"),
        )
        self.assertEqual(
            classify_yosys_result(1, "ERROR: No SAT model available for async FF cell ($adff)."),
            ("error", None, "unsupported"),
        )
        self.assertEqual(classify_yosys_result(0, ""), ("error", None, "missing_proof"))

    def test_summarize_yosys_error_extracts_counterexample_compactly(self):
        log = (
            "Solving problem...\n"
            "SAT proof finished - model found: FAIL!\n"
            "  Signal Name Dec Hex Bin\n"
            "  \\gate_out 4 4 00000100\n"
            "  \\gold_out 36 24 00100100\n"
            "  \\in_a 20 14 00010100\n"
            "  \\trigger 1 1 1\n"
            "ERROR: Called with -verify and proof did fail!\n"
        )
        summary = summarize_yosys_error(log, "not_equivalent")
        self.assertIn("counterexample found:", summary)
        self.assertIn("gold_out=36(0x24)", summary)
        self.assertIn("gate_out=4(0x4)", summary)
        self.assertNotIn("trigger=", summary)

    def test_summarize_yosys_error_picks_first_failing_step_for_sequential_cex(self):
        log = (
            "SAT proof finished - model found: FAIL!\n"
            "  1 \\gold_y 0 0 0\n"
            "  1 \\gate_y 0 0 0\n"
            "  1 \\trigger 0 0 0\n"
            "  2 \\gold_y 5 5 101\n"
            "  2 \\gate_y 3 3 011\n"
            "  2 \\trigger 1 1 1\n"
            "  3 \\gold_y 9 9 1001\n"
            "  3 \\gate_y 9 9 1001\n"
            "  3 \\trigger 0 0 0\n"
            "ERROR: Called with -verify and proof did fail!\n"
        )
        summary = summarize_yosys_error(log, "not_equivalent")
        self.assertIn("counterexample found (step 2):", summary)
        self.assertIn("gold_y=5(0x5)", summary)
        self.assertIn("gate_y=3(0x3)", summary)

    def test_abc_pdr_and_tempinduct_classifications_never_misclassify_induction_fail(self):
        self.assertEqual(
            classify_abc_pdr_result(0, "Property proved.  Time = 0.03 sec"),
            ("success", True, None, None),
        )
        self.assertEqual(
            classify_abc_pdr_result(0, 'Output 0 of miter "m" was asserted in frame 10.  Time = 0.14 sec'),
            ("failed", False, "not_equivalent", 10),
        )
        self.assertEqual(
            classify_tempinduct_result(0, "Base case for induction length 4 proven.\nInduction step proven: SUCCESS!"),
            ("success", True, None),
        )
        self.assertEqual(
            classify_tempinduct_result(1, "Base case for induction length 3 failed.\nERROR: Called with -verify"),
            ("failed", False, "not_equivalent"),
        )
        # Induction step hitting maxsteps is a pseudo-CEX -> MUST stay unproven, not not_equivalent!
        self.assertEqual(
            classify_tempinduct_result(
                1,
                "Base case for induction length 8 proven.\n"
                "Induction step failed. Maximum number of steps reached.\n"
                "ERROR: Called with -verify and proof did fail!",
            ),
            ("error", None, "unproven"),
        )

    def test_pdr_wrapper_and_tempinduct_scripts_handle_reset_polarity(self):
        wrapper = build_pdr_wrapper_verilog(
            inputs=[("clk", 1), ("rst_n", 1), ("data", 8)],
            clock="clk",
            reset="rst_n",
            reset_active_low=True,
        )
        self.assertIn("always @(posedge in_clk) started <= 1'b1;", wrapper)
        self.assertIn("wire eff_rst_n = started ? in_rst_n : 1'b0;", wrapper)
        self.assertIn("assign bad = started & trig;", wrapper)

        ti_script = build_sequential_tempinduct_script(
            golden="/fixtures/g.v",
            candidate="/fixtures/c.v",
            top="TopModule",
            maxsteps=10,
            reset="rst_n",
            reset_active_low=True,
        )
        self.assertIn("-tempinduct -tempinduct-def -maxsteps 10", ti_script)
        self.assertIn("-set-at 1 in_rst_n 0 -set-at 2 in_rst_n 1", ti_script)

    def test_summarize_yosys_error_parses_wide_binary_counterexample_and_diff(self):
        b_gold = "0" * 64 + "1"
        b_gate = "0" * 60 + "10001"
        log = (
            "SAT proof finished - model found: FAIL!\n"
            f"  1 \\gold_result -- -- {b_gold}\n"
            f"  1 \\gate_result -- -- {b_gold}\n"
            "  1 \\trigger 0 0 0\n"
            f"  3 \\gold_result -- -- {b_gold}\n"
            f"  3 \\gate_result -- -- {b_gate}\n"
            "  3 \\trigger 1 1 1\n"
            "ERROR: Called with -verify and proof did fail!\n"
        )
        summary = summarize_yosys_error(log, "not_equivalent")
        self.assertIn("counterexample found (step 3):", summary)
        self.assertIn("diff_result=65'h10", summary)
        self.assertIn("gold_result=65'h1", summary)
        self.assertIn("gate_result=65'h11", summary)


if __name__ == "__main__":
    unittest.main()
