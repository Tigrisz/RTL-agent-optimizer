"""A 主控自测：验证流程、记录落盘、每轮都有决策。

不依赖仓库里的其他模块；跑之前会自动生成一个小 RTL。
"""
from __future__ import annotations

import json
import os
import shutil
import unittest

from src.controller.loop import Controller

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "tests", "_run")

RTL = """module opt_top #(
    parameter W = 8
) (
    input  wire [W-1:0] a,
    input  wire [W-1:0] b,
    output wire [2*W-1:0] y
);
    assign y = a * b;
endmodule
"""


class TestController(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(WORK, ignore_errors=True)
        os.makedirs(WORK, exist_ok=True)
        self.rtl = os.path.join(WORK, "opt_top.v")
        with open(self.rtl, "w", encoding="utf-8") as fh:
            fh.write(RTL)

    def tearDown(self):
        shutil.rmtree(WORK, ignore_errors=True)

    def test_runs_and_records(self):
        workdir = os.path.join(WORK, "case")
        ctrl = Controller(workdir=workdir, case="opt_top", top="opt_top",
                          design_id="self_test", backend="mock",
                          max_iters=3, patience=5, log=lambda _m: None)
        state = ctrl.run(self.rtl)

        self.assertTrue(state.records)
        self.assertEqual(state.stop_reason, "max_iters")
        self.assertTrue(os.path.isfile(os.path.join(workdir, "run.json")))
        self.assertTrue(os.path.isfile(os.path.join(workdir, "report.md")))

        with open(os.path.join(workdir, "run.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["design_id"], "self_test")
        self.assertTrue(data["has_mock"])
        for rec in data["records"]:
            # 每轮都必须有决策和原因，不能有空记录
            self.assertTrue(rec["decision"])
            self.assertTrue(rec["reason"])

    def test_score_objective_and_guardrails(self):
        base_ev = {"status": "success", "area": 100.0, "delay": 1.0}
        # 面积略降但延时变差且综合收益为正（0.5*0.1 + 0.3*(-0.1) = +0.02）
        cand1 = {"status": "success", "area": 90.0, "delay": 1.1, "timing_met": True}
        hs1 = Controller._hw_score(base_ev, cand1)
        self.assertAlmostEqual(hs1, 0.02)
        ver_ok = {"status": "success", "equivalent": True}
        dec1, _ = Controller._decide(
            ver_ok, cand1, 100.0, True, True,
            objective="score", best_hw_score=0.0, hw_score=hs1, base_area=100.0, max_area_ratio=1.10,
        )
        self.assertEqual(dec1, "accepted")

        # 面积不变但延时明显降低（0.5*0 + 0.3*0.2 = +0.06 > +0.02）
        cand2 = {"status": "success", "area": 100.0, "delay": 0.8, "timing_met": True}
        hs2 = Controller._hw_score(base_ev, cand2)
        self.assertAlmostEqual(hs2, 0.06)
        dec2, _ = Controller._decide(
            ver_ok, cand2, 90.0, True, True,
            objective="score", best_hw_score=hs1, hw_score=hs2, base_area=100.0, max_area_ratio=1.10,
        )
        self.assertEqual(dec2, "accepted")

        # 面积暴涨超过 max_area_ratio=1.10 时即便延时极快也不接受
        cand3 = {"status": "success", "area": 115.0, "delay": 0.2, "timing_met": True}
        hs3 = Controller._hw_score(base_ev, cand3)
        dec3, _ = Controller._decide(
            ver_ok, cand3, 90.0, True, True,
            objective="score", best_hw_score=hs2, hw_score=hs3, base_area=100.0, max_area_ratio=1.10,
        )
        self.assertEqual(dec3, "rejected_metric")

        # 延时超限（timing_met=False）必拒
        cand4 = {"status": "success", "area": 50.0, "delay": 2.0, "timing_met": False}
        dec4, _ = Controller._decide(
            ver_ok, cand4, 90.0, True, True,
            objective="score", best_hw_score=hs2, hw_score=0.1, base_area=100.0, max_area_ratio=1.10,
        )
        self.assertEqual(dec4, "rejected_timing")

    def test_detect_rtl_interface(self):
        from src.controller.main import detect_rtl_interface

        comb = os.path.join(WORK, "comb.v")
        with open(comb, "w", encoding="utf-8") as fh:
            fh.write("module comb_add(input [7:0] a, input [7:0] b, output [8:0] y); assign y = a + b; endmodule\n")
        info_c = detect_rtl_interface(comb)
        self.assertEqual(info_c["top"], "comb_add")
        self.assertFalse(info_c["sequential"])
        self.assertIsNone(info_c["clock"])

        seq_async = os.path.join(WORK, "seq_async.v")
        with open(seq_async, "w", encoding="utf-8") as fh:
            fh.write(
                "module pipe_acc(input clk, input rst_n, input [7:0] d, output reg [7:0] q);\n"
                "  always @(posedge clk or negedge rst_n) begin\n"
                "    if (!rst_n) q <= 0; else q <= d;\n"
                "  end\n"
                "endmodule\n"
            )
        info_a = detect_rtl_interface(seq_async)
        self.assertEqual(info_a["top"], "pipe_acc")
        self.assertTrue(info_a["sequential"])
        self.assertEqual(info_a["clock"], "clk")
        self.assertEqual(info_a["reset"], "rst_n")
        self.assertTrue(info_a["reset_active_low"])

        seq_sync = os.path.join(WORK, "seq_sync.v")
        with open(seq_sync, "w", encoding="utf-8") as fh:
            fh.write(
                "module lifo_sync(input clk, input Rst, input [3:0] d, output reg [3:0] q);\n"
                "  always @(posedge clk) begin\n"
                "    if (Rst == 1) q <= 0; else q <= d;\n"
                "  end\n"
                "endmodule\n"
            )
        info_s = detect_rtl_interface(seq_sync)
        self.assertEqual(info_s["top"], "lifo_sync")
        self.assertTrue(info_s["sequential"])
        self.assertEqual(info_s["clock"], "clk")
        self.assertEqual(info_s["reset"], "Rst")
        self.assertFalse(info_s["reset_active_low"])

        # Multi-module file with helper submodule declared first + Pulp-style clk_i / rst_ni naming
        multi = os.path.join(WORK, "multi_hidden.v")
        with open(multi, "w", encoding="utf-8") as fh:
            fh.write(
                "module sub_add(input [7:0] x, input [7:0] y, output [7:0] s); assign s = x + y; endmodule\n"
                "module hidden_top(input clk_i, input rst_ni, input [7:0] a, b, output reg [7:0] q);\n"
                "  wire [7:0] w;\n"
                "  sub_add u0(.x(a), .y(b), .s(w));\n"
                "  always @(posedge clk_i or negedge rst_ni) begin\n"
                "    if (!rst_ni) q <= 8'd0; else q <= w;\n"
                "  end\n"
                "endmodule\n"
            )
        info_m = detect_rtl_interface(multi)
        self.assertEqual(info_m["top"], "hidden_top")
        self.assertTrue(info_m["sequential"])
        self.assertEqual(info_m["clock"], "clk_i")
        self.assertEqual(info_m["reset"], "rst_ni")
        self.assertTrue(info_m["reset_active_low"])

    def test_pareto_stepping_stone_reasoner_escalation_and_tiny_early_stop(self):
        # 1) Pareto stepping stone on -10% area rejected_metric + reasoner cap at max_reasoner_calls=2
        workdir1 = os.path.join(WORK, "pareto_reasoner")
        ctrl1 = Controller(
            workdir=workdir1, case="c_test", top="opt_top", design_id="t1",
            backend="custom", max_iters=5, patience=5, reasoner_fallback=True, max_reasoner_calls=2,
            log=lambda _m: None,
        )
        opt_calls = []

        def fake_opt(current_rtl, feedback, context, history_path, backend):
            opt_calls.append((current_rtl, dict(feedback or {})))
            idx = len(opt_calls)
            cand = os.path.join(workdir1, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            }

        eval_seq = [
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},
            {"status": "success", "area": 90.0, "delay": 1.25, "delay_unit": "ns", "timing_met": True, "cell_count": 90},   # -10% area, hw=-0.025 -> stepping stone!
            {"status": "success", "area": 90.0, "delay": 0.90, "delay_unit": "ns", "timing_met": True, "cell_count": 90},   # timing_repair succeeds: hw=+0.08 -> accepted!
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # no improve
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # no improve
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # no improve
        ]
        ctrl1.optimizer = fake_opt
        ctrl1.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl1.evaluator = lambda r, cst=None: eval_seq.pop(0)
        state1 = ctrl1.run(self.rtl)

        self.assertEqual(state1.records[0]["decision"], "rejected_metric")
        self.assertEqual(state1.records[1]["decision"], "accepted")
        self.assertTrue(opt_calls[1][1].get("timing_repair"))
        self.assertTrue(opt_calls[1][1].get("use_reasoner"))
        self.assertEqual(opt_calls[1][0], state1.records[0]["candidate_path"])
        self.assertLessEqual(sum(1 for r in state1.records if r.get("used_reasoner")), 2)

        # 2) Tiny-circuit early stop (cell_count <= 35, positive gain, 2 non-improving rounds -> tiny_converged)
        workdir2 = os.path.join(WORK, "tiny_stop")
        ctrl2 = Controller(
            workdir=workdir2, case="tiny", top="opt_top", design_id="t2",
            backend="custom", max_iters=5, patience=4, log=lambda _m: None,
        )
        tiny_evals = [
            {"status": "success", "area": 40.0, "delay": 0.2, "delay_unit": "ns", "timing_met": True, "cell_count": 28},
            {"status": "success", "area": 38.0, "delay": 0.19, "delay_unit": "ns", "timing_met": True, "cell_count": 27},
            {"status": "success", "area": 40.0, "delay": 0.2, "delay_unit": "ns", "timing_met": True, "cell_count": 28},
            {"status": "success", "area": 40.0, "delay": 0.2, "delay_unit": "ns", "timing_met": True, "cell_count": 28},
        ]
        t_calls = 0

        def fake_opt2(current_rtl, feedback, context, history_path, backend):
            nonlocal t_calls
            t_calls += 1
            cand = os.path.join(workdir2, f"cand_{t_calls}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": "s",
                "run_id": f"r{t_calls}", "is_mock": False, "is_duplicate": False,
            }

        ctrl2.optimizer = fake_opt2
        ctrl2.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl2.evaluator = lambda r, cst=None: tiny_evals.pop(0)
        state2 = ctrl2.run(self.rtl)
        self.assertEqual(state2.stop_reason, "tiny_converged")
        self.assertEqual(len(state2.records), 3)

    def test_high_gain_early_stop_and_no_reasoner_after_positive_gain(self):
        workdir = os.path.join(WORK, "high_gain_stop")
        ctrl = Controller(
            workdir=workdir, case="hg", top="opt_top", design_id="t3",
            backend="custom", max_iters=5, patience=4,
            reasoner_fallback=True, max_reasoner_calls=1, log=lambda _m: None,
        )
        calls = []

        def fake_opt(current_rtl, feedback, context, history_path, backend):
            calls.append(dict(feedback or {}))
            idx = len(calls)
            cand = os.path.join(workdir, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        eval_seq = [
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 120},
            {"status": "success", "area": 85.0, "delay": 0.95, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # hw=+0.09 -> accepted
            {"status": "success", "area": 85.0, "delay": 0.95, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # no improve #1
            {"status": "success", "area": 85.0, "delay": 0.95, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # no improve #2 -> high_gain_converged
        ]
        ctrl.optimizer = fake_opt
        ctrl.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl.evaluator = lambda r, cst=None: eval_seq.pop(0)
        state = ctrl.run(self.rtl)
        self.assertEqual(state.stop_reason, "high_gain_converged")
        self.assertEqual(len(state.records), 3)
        self.assertFalse(any(r.get("used_reasoner") for r in state.records))

    def test_delay_polish_triggers_after_strong_area_reduction(self):
        workdir = os.path.join(WORK, "delay_polish")
        ctrl = Controller(
            workdir=workdir, case="dp", top="opt_top", design_id="t4",
            backend="custom", max_iters=3, patience=4, log=lambda _m: None,
        )
        seen_fb = []

        def fake_opt(current_rtl, feedback, context, history_path, backend):
            seen_fb.append(dict(feedback or {}))
            idx = len(seen_fb)
            cand = os.path.join(workdir, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        eval_seq = [
            {"status": "success", "area": 1000.0, "delay": 1.0, "delay_unit": "ns", "delay_ltp": 32, "seq_area_ratio": 0.65, "timing_met": True, "cell_count": 300},
            {"status": "success", "area": 840.0, "delay": 0.99, "delay_unit": "ns", "delay_ltp": 31, "seq_area_ratio": 0.60, "timing_met": True, "cell_count": 240},  # -16% area, -1% delay -> delay_polish!
            {"status": "success", "area": 860.0, "delay": 0.78, "delay_unit": "ns", "delay_ltp": 24, "seq_area_ratio": 0.58, "timing_met": True, "cell_count": 250},  # polish succeeds!
            {"status": "success", "area": 860.0, "delay": 0.78, "delay_unit": "ns", "delay_ltp": 24, "seq_area_ratio": 0.58, "timing_met": True, "cell_count": 250},
        ]
        ctrl.optimizer = fake_opt
        ctrl.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl.evaluator = lambda r, cst=None: eval_seq.pop(0)
        state = ctrl.run(self.rtl)
        self.assertTrue(seen_fb[1].get("delay_polish"))
        self.assertFalse(seen_fb[2].get("delay_polish"))
        self.assertAlmostEqual(state.best["hw_score"], 0.5 * 0.14 + 0.3 * 0.22, places=4)

    def test_dual_rescue_alt_candidate_and_relaxed_plateau(self):
        workdir = os.path.join(WORK, "dual_rescue")
        ctrl = Controller(
            workdir=workdir, case="dr", top="opt_top", design_id="t5",
            backend="custom", max_iters=4, patience=4, log=lambda _m: None,
        )
        seen_fb = []

        def fake_opt(current_rtl, feedback, context, history_path, backend):
            seen_fb.append(dict(feedback or {}))
            idx = len(seen_fb)
            cand = os.path.join(workdir, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            out = {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }
            if feedback and feedback.get("dual_rescue"):
                alt = os.path.join(workdir, f"alt_{idx}.v")
                with open(alt, "w", encoding="utf-8") as fh:
                    fh.write(RTL)
                out["alt_candidate"] = {
                    "candidate_path": alt, "run_id": f"alt_{idx}", "strategy": "alt_win",
                }
            return out

        eval_map = [
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # base
            {"status": "success", "area": 100.3, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # it1: hw=-0.0015
            {"status": "success", "area": 100.4, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # it2: hw=-0.0020 -> near_zero_streak=2 -> plateau + dual_rescue!
            {"status": "success", "area": 100.2, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # it3 primary: rejected_metric
            {"status": "success", "area": 92.0, "delay": 0.90, "delay_unit": "ns", "timing_met": True, "cell_count": 90},    # it3 alt: accepted (+0.07)!
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},   # it4: no_improve -> high_gain_converged
        ]
        ctrl.optimizer = fake_opt
        ctrl.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl.evaluator = lambda r, cst=None: eval_map.pop(0)
        state = ctrl.run(self.rtl)
        self.assertTrue(seen_fb[2].get("metric_plateau"))
        self.assertTrue(seen_fb[2].get("dual_rescue"))
        self.assertEqual(state.records[2]["decision"], "accepted")
        self.assertEqual(state.records[2]["strategy"], "alt_win")
        self.assertEqual(state.stop_reason, "high_gain_converged")

    def test_hybrid_dual_rescue_triggers_during_repair_and_low_gain_early_stop(self):
        # 1) Hybrid dual-rescue must NOT be blocked when stuck at 0.0 during repair
        workdir = os.path.join(WORK, "hybrid_dr")
        ctrl = Controller(
            workdir=workdir, case="hdr", top="opt_top", design_id="t6",
            backend="custom", max_iters=5, patience=4, log=lambda _m: None,
        )
        seen_fb = []

        def fake_opt(current_rtl, feedback, context, history_path, backend):
            seen_fb.append(dict(feedback or {}))
            idx = len(seen_fb)
            cand = os.path.join(workdir, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        ver_seq = [
            {"status": "failed", "equivalent": False, "error_type": "not_equivalent", "error_log": "cex1"},  # it1 -> repair
            {"status": "failed", "equivalent": False, "error_type": "not_equivalent", "error_log": "cex2"},  # it2 -> repair + no_improve=2 -> hybrid dual_rescue!
            {"status": "success", "equivalent": True},  # it3 accepted (+0.015)
            {"status": "success", "equivalent": True},  # it4 no_improve #1
            {"status": "success", "equivalent": True},  # it5 no_improve #2
        ]
        eval_seq = [
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},  # base
            {"status": "success", "area": 97.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 97},    # it3: hw=+0.015
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},
        ]
        ctrl.optimizer = fake_opt
        ctrl.verifier = lambda g, c, cfg=None: ver_seq.pop(0)
        ctrl.evaluator = lambda r, cst=None: eval_seq.pop(0)
        state = ctrl.run(self.rtl)
        self.assertTrue(seen_fb[2].get("dual_rescue"))
        self.assertTrue(seen_fb[2].get("fresh_explore_rtl_path"))
        self.assertEqual(state.records[2]["decision"], "accepted")

        # 2) Low-gain early stop (0 < best_hw_score < 0.025, 3 non-improving rounds -> low_gain_converged)
        workdir2 = os.path.join(WORK, "low_gain_stop")
        ctrl2 = Controller(
            workdir=workdir2, case="lg", top="opt_top", design_id="t7",
            backend="custom", max_iters=5, patience=4, log=lambda _m: None,
        )
        c2 = 0

        def fake_opt2(current_rtl, feedback, context, history_path, backend):
            nonlocal c2
            c2 += 1
            cand = os.path.join(workdir2, f"cand_{c2}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": "s",
                "run_id": f"r{c2}", "is_mock": False, "is_duplicate": False,
            }

        eval_seq2 = [
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},
            {"status": "success", "area": 98.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 98},  # hw=+0.01
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},
        ]
        ctrl2.optimizer = fake_opt2
        ctrl2.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl2.evaluator = lambda r, cst=None: eval_seq2.pop(0)
        state2 = ctrl2.run(self.rtl)
        self.assertEqual(state2.stop_reason, "low_gain_converged")
        self.assertEqual(len(state2.records), 4)

    def test_duplicate_during_repair_resets_current_rtl_to_best(self):
        workdir = os.path.join(WORK, "dup_repair_reset")
        ctrl = Controller(
            workdir=workdir, case="drr", top="opt_top", design_id="t8",
            backend="custom", max_iters=3, patience=4, log=lambda _m: None,
        )
        seen_rtl = []

        def fake_opt(current_rtl, feedback, context, history_path, backend):
            seen_rtl.append(current_rtl)
            idx = len(seen_rtl)
            if idx == 2:
                return {
                    "status": "failed", "candidate_path": None, "strategy": "dup",
                    "error_type": "duplicate", "duplicate_of": "r1",
                    "is_mock": False, "is_duplicate": True,
                }
            cand = os.path.join(workdir, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        ver_seq = [
            {"status": "failed", "equivalent": False, "error_type": "not_equivalent", "error_log": "cex1"},
            {"status": "success", "equivalent": True},
        ]
        eval_seq = [
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 100},
            {"status": "success", "area": 90.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 90},
        ]
        ctrl.optimizer = fake_opt
        ctrl.verifier = lambda g, c, cfg=None: ver_seq.pop(0)
        ctrl.evaluator = lambda r, cst=None: eval_seq.pop(0)
        state = ctrl.run(self.rtl)
        # it2 received broken cand_1 (repair), returned duplicate -> it3 MUST reset to best.v!
        self.assertTrue(seen_rtl[1].endswith("cand_1.v"))
        self.assertTrue(seen_rtl[2].endswith("best.v"))
        self.assertEqual(state.records[2]["decision"], "accepted")

    def test_delay_polish_triggers_on_sequential_adder_critical_path(self):
        workdir = os.path.join(WORK, "adder_cp_polish")
        ctrl = Controller(
            workdir=workdir, case="acp", top="opt_top", design_id="t9",
            backend="custom", max_iters=2, patience=4, log=lambda _m: None,
        )
        seen_fb = []

        def fake_opt(current_rtl, feedback, context, history_path, backend):
            seen_fb.append(dict(feedback or {}))
            idx = len(seen_fb)
            cand = os.path.join(workdir, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        eval_seq = [
            {"status": "success", "area": 400.0, "delay": 0.55, "delay_unit": "ns", "delay_ltp": 19, "seq_area_ratio": 0.45,
             "critical_path": {"start": "NEG_DIV[1]", "end": "$wreduce$1.Y", "length": 19}, "timing_met": True, "cell_count": 200},
            {"status": "success", "area": 398.0, "delay": 0.535, "delay_unit": "ns", "delay_ltp": 19, "seq_area_ratio": 0.45,
             "critical_path": {"start": "NEG_DIV[1]", "end": "$wreduce$1.Y", "length": 19}, "timing_met": True, "cell_count": 198},
            {"status": "success", "area": 401.0, "delay": 0.45, "delay_unit": "ns", "delay_ltp": 16, "seq_area_ratio": 0.45,
             "critical_path": {"start": "NEG_DIV[1]", "end": "$wreduce$1.Y", "length": 16}, "timing_met": True, "cell_count": 202},
        ]
        ctrl.optimizer = fake_opt
        ctrl.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl.evaluator = lambda r, cst=None: eval_seq.pop(0)
        state = ctrl.run(self.rtl)
        self.assertTrue(seen_fb[1].get("delay_polish"))
        self.assertGreater(state.best["hw_score"], 0.05)

        # FF-dominated circuit (seq_area_ratio >= 0.60) with tiny area gain (< 10%)
        # must NOT prematurely fire adder_cp_polish before FF area reduction.
        workdir_hi = os.path.join(WORK, "adder_cp_polish_hi_ff")
        ctrl_hi = Controller(
            workdir=workdir_hi, case="acphi", top="opt_top", design_id="t9b",
            backend="custom", max_iters=2, patience=4, log=lambda _m: None,
        )
        seen_fb_hi = []

        def fake_opt_hi(current_rtl, feedback, context, history_path, backend):
            seen_fb_hi.append(dict(feedback or {}))
            idx = len(seen_fb_hi)
            cand = os.path.join(workdir_hi, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        eval_seq_hi = [
            {"status": "success", "area": 1000.0, "delay": 0.90, "delay_unit": "ns", "delay_ltp": 33, "seq_area_ratio": 0.77,
             "critical_path": {"start": "pipe_a[0]", "end": "$alu.CO[15]", "length": 33}, "timing_met": True, "cell_count": 300},
            {"status": "success", "area": 998.0, "delay": 0.90, "delay_unit": "ns", "delay_ltp": 33, "seq_area_ratio": 0.77,
             "critical_path": {"start": "pipe_a[0]", "end": "$alu.CO[15]", "length": 33}, "timing_met": True, "cell_count": 299},
            {"status": "success", "area": 830.0, "delay": 0.89, "delay_unit": "ns", "delay_ltp": 33, "seq_area_ratio": 0.72,
             "critical_path": {"start": "pipe_a[0]", "end": "$alu.CO[15]", "length": 33}, "timing_met": True, "cell_count": 240},
        ]
        ctrl_hi.optimizer = fake_opt_hi
        ctrl_hi.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl_hi.evaluator = lambda r, cst=None: eval_seq_hi.pop(0)
        ctrl_hi.run(self.rtl)
        self.assertFalse(seen_fb_hi[1].get("delay_polish"))

    def test_parallel_high_roi_selection_and_timing_explosion_guard(self):
        # 1) Heavy-FF iter-1 runs dual_focus parallel and picks strictly higher hw_score from alt_candidate
        #    even when primary was already accepted with tiny gain; then delay_polish runs dual_focus parallel
        #    and on failure early-stops cleanly (high_gain_converged) without costly serial repair.
        workdir1 = os.path.join(WORK, "dp_parallel_select")
        ctrl1 = Controller(
            workdir=workdir1, case="dpp", top="opt_top", design_id="t10",
            backend="custom", max_iters=4, patience=4, log=lambda _m: None,
        )
        seen_fb1 = []

        def fake_opt1(current_rtl, feedback, context, history_path, backend):
            seen_fb1.append(dict(feedback or {}))
            idx = len(seen_fb1)
            cand = os.path.join(workdir1, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            res = {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }
            if idx == 1:
                alt = os.path.join(workdir1, "cand_1_alt.v")
                with open(alt, "w", encoding="utf-8") as fh:
                    fh.write(RTL)
                res["alt_candidate"] = {"candidate_path": alt, "run_id": "r1_alt", "strategy": "s1_alt"}
            return res

        ver1 = [
            {"status": "success", "equivalent": True},  # it1 primary (tiny gain)
            {"status": "success", "equivalent": True},  # it1 alt (strong FF reduction)
            {"status": "failed", "equivalent": False, "error_type": "not_equivalent", "error_log": "cex_dp"},
        ]
        ev1 = [
            {"status": "success", "area": 1000.0, "delay": 1.0, "delay_unit": "ns", "delay_ltp": 33, "seq_area": 700.0, "seq_area_ratio": 0.70, "timing_met": True, "cell_count": 300},
            {"status": "success", "area": 998.0, "delay": 1.0, "delay_unit": "ns", "delay_ltp": 33, "seq_area": 700.0, "seq_area_ratio": 0.70, "timing_met": True, "cell_count": 299},
            {"status": "success", "area": 830.0, "delay": 0.99, "delay_unit": "ns", "delay_ltp": 31, "seq_area": 540.0, "seq_area_ratio": 0.65, "timing_met": True, "cell_count": 240},
        ]
        ctrl1.optimizer = fake_opt1
        ctrl1.verifier = lambda g, c, cfg=None: ver1.pop(0)
        ctrl1.evaluator = lambda r, cst=None: ev1.pop(0)
        st1 = ctrl1.run(self.rtl)
        self.assertTrue(seen_fb1[0].get("dual_rescue") and seen_fb1[0].get("dual_focus"))
        self.assertEqual(st1.records[0]["run_id"], "r1_alt")  # strictly higher alt_candidate won!
        self.assertTrue(seen_fb1[1].get("delay_polish") and seen_fb1[1].get("dual_rescue") and seen_fb1[1].get("dual_focus"))
        self.assertEqual(st1.stop_reason, "high_gain_converged")
        self.assertEqual(len(st1.records), 2)

        # 2) Deep comb chain (ltp > 80) must NOT fire comb_arith_polish
        workdir_deep = os.path.join(WORK, "deep_comb_guard")
        ctrl_deep = Controller(
            workdir=workdir_deep, case="dcg", top="opt_top", design_id="t10b",
            backend="custom", max_iters=2, patience=4, log=lambda _m: None,
        )
        seen_fb_deep = []

        def fake_opt_deep(current_rtl, feedback, context, history_path, backend):
            seen_fb_deep.append(dict(feedback or {}))
            idx = len(seen_fb_deep)
            cand = os.path.join(workdir_deep, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        ev_deep = [
            {"status": "success", "area": 780.0, "delay": 3.20, "delay_unit": "ns", "delay_ltp": 117, "seq_area_ratio": 0.0, "timing_met": True, "cell_count": 680},
            {"status": "success", "area": 710.0, "delay": 3.24, "delay_unit": "ns", "delay_ltp": 104, "seq_area_ratio": 0.0, "timing_met": True, "cell_count": 600},
            {"status": "success", "area": 710.0, "delay": 3.24, "delay_unit": "ns", "delay_ltp": 104, "seq_area_ratio": 0.0, "timing_met": True, "cell_count": 600},
        ]
        ctrl_deep.optimizer = fake_opt_deep
        ctrl_deep.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl_deep.evaluator = lambda r, cst=None: ev_deep.pop(0)
        ctrl_deep.run(self.rtl)
        self.assertFalse(seen_fb_deep[1].get("delay_polish"))

        # 3) Timing explosion (>1.5x limit) must NOT enter timing_repair, and 0-gain runs full max_iters=5
        workdir2 = os.path.join(WORK, "explode_guard")
        ctrl2 = Controller(
            workdir=workdir2, case="eg", top="opt_top", design_id="t11",
            backend="custom", max_iters=5, patience=4, log=lambda _m: None,
        )
        seen_fb2 = []

        def fake_opt2(current_rtl, feedback, context, history_path, backend):
            seen_fb2.append((current_rtl, dict(feedback or {})))
            idx = len(seen_fb2)
            cand = os.path.join(workdir2, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        ev2 = [
            {"status": "success", "area": 1000.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 300},  # limit=1.35
            {"status": "success", "area": 750.0, "delay": 2.50, "delay_unit": "ns", "timing_met": False, "cell_count": 200}, # >1.5x limit -> NO timing_repair!
            {"status": "success", "area": 1000.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 300},
            {"status": "success", "area": 1000.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 300},
            {"status": "success", "area": 1000.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 300},
            {"status": "success", "area": 900.0, "delay": 0.95, "delay_unit": "ns", "timing_met": True, "cell_count": 260},  # it5 breaks zero!
        ]
        ctrl2.optimizer = fake_opt2
        ctrl2.verifier = lambda g, c, cfg=None: {"status": "success", "equivalent": True}
        ctrl2.evaluator = lambda r, cst=None: ev2.pop(0)
        st2 = ctrl2.run(self.rtl)
        self.assertFalse(seen_fb2[1][1].get("timing_repair"))
        self.assertTrue(seen_fb2[1][0].endswith("best.v"))
        self.assertEqual(len(st2.records), 5)
        self.assertEqual(st2.records[4]["decision"], "accepted")

        # 4) Ultra-high gain (>=0.05) with delay_polish_done must NOT enter redundant repair on verify fail;
        #    it must revert to best.v and stop immediately with high_gain_converged, and feedback carries best_hw_score.
        workdir3 = os.path.join(WORK, "hi_gain_no_repair")
        ctrl3 = Controller(
            workdir=workdir3, case="hgnr", top="opt_top", design_id="t12",
            backend="custom", max_iters=5, patience=4, log=lambda _m: None,
        )
        seen_fb3 = []

        def fake_opt3(current_rtl, feedback, context, history_path, backend):
            seen_fb3.append(dict(feedback or {}))
            idx = len(seen_fb3)
            cand = os.path.join(workdir3, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        ver3 = [
            {"status": "success", "equivalent": True},
            {"status": "success", "equivalent": True},
            {"status": "failed", "equivalent": False, "error_type": "not_equivalent", "error_log": "cex_post_dp"},
        ]
        ev3 = [
            {"status": "success", "area": 1000.0, "delay": 1.0, "delay_unit": "ns", "delay_ltp": 33, "seq_area_ratio": 0.70, "timing_met": True, "cell_count": 300},
            {"status": "success", "area": 830.0, "delay": 0.99, "delay_unit": "ns", "delay_ltp": 31, "seq_area_ratio": 0.65, "timing_met": True, "cell_count": 240},
            {"status": "success", "area": 850.0, "delay": 0.76, "delay_unit": "ns", "delay_ltp": 24, "seq_area_ratio": 0.63, "timing_met": True, "cell_count": 250},
        ]
        ctrl3.optimizer = fake_opt3
        ctrl3.verifier = lambda g, c, cfg=None: ver3.pop(0)
        ctrl3.evaluator = lambda r, cst=None: ev3.pop(0)
        st3 = ctrl3.run(self.rtl)
        self.assertGreater(seen_fb3[1].get("best_hw_score", 0.0), 0.08)
        self.assertGreater(seen_fb3[2].get("best_hw_score", 0.0), 0.14)
        self.assertEqual(st3.stop_reason, "high_gain_converged")
        self.assertEqual(len(st3.records), 3)  # stopped immediately at it3 without wasting it4 repair!

        # 5) Every repair round (both at zero gain and post-positive-gain) attaches best.v as reference_rtl
        #    so first-round repairs always have ground-truth reference semantics.
        workdir4 = os.path.join(WORK, "ref_rtl_guard")
        ctrl4 = Controller(
            workdir=workdir4, case="rrg", top="opt_top", design_id="t13",
            backend="custom", max_iters=4, patience=4, log=lambda _m: None,
        )
        seen_fb4 = []

        def fake_opt4(current_rtl, feedback, context, history_path, backend):
            seen_fb4.append(dict(feedback or {}))
            idx = len(seen_fb4)
            cand = os.path.join(workdir4, f"cand_{idx}.v")
            with open(cand, "w", encoding="utf-8") as fh:
                fh.write(RTL)
            return {
                "status": "success", "candidate_path": cand, "strategy": f"s{idx}",
                "run_id": f"r{idx}", "is_mock": False, "is_duplicate": False,
            }

        ver4 = [
            {"status": "failed", "equivalent": False, "error_type": "not_equivalent", "error_log": "cex1"},
            {"status": "success", "equivalent": True},
            {"status": "failed", "equivalent": False, "error_type": "not_equivalent", "error_log": "cex2"},
            {"status": "success", "equivalent": True},
        ]
        ev4 = [
            {"status": "success", "area": 100.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 50},
            {"status": "success", "area": 95.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 48},
            {"status": "success", "area": 95.0, "delay": 1.0, "delay_unit": "ns", "timing_met": True, "cell_count": 48},
        ]
        ctrl4.optimizer = fake_opt4
        ctrl4.verifier = lambda g, c, cfg=None: ver4.pop(0)
        ctrl4.evaluator = lambda r, cst=None: ev4.pop(0)
        ctrl4.run(self.rtl)
        # it2 is round-1 repair while best_hw_score == 0.0 -> MUST include reference_rtl
        self.assertTrue(seen_fb4[1].get("repair"))
        self.assertTrue(bool(seen_fb4[1].get("reference_rtl")))
        # it4 is round-1 repair after best_hw_score > 0.0 -> MUST ALSO include reference_rtl
        self.assertTrue(seen_fb4[3].get("repair"))
        self.assertTrue(bool(seen_fb4[3].get("reference_rtl")))


if __name__ == "__main__":
    unittest.main()
