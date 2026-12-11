import tempfile, unittest, json
from pathlib import Path
from src.optimization.optimizer import Optimizer, digest, RULES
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


class TestControllerAdapter(unittest.TestCase):
    def test_controller_mock_adapter(self):
        from src.optimization import optimize
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            p = root / 'gold.v'
            p.write_text(RTL, encoding='utf-8')
            history_path = root / 'case_run' / 'history.jsonl'
            res = optimize(
                current_rtl=str(p),
                feedback=None,
                context={'top': 'unit', 'constraints': {'delay_limit': 10}},
                history_path=str(history_path),
                backend='mock',
            )
            self.assertEqual(res['status'], 'success')
            self.assertTrue(res['is_mock'])
            self.assertFalse(res['is_duplicate'])
            self.assertTrue(Path(res['candidate_path']).is_file())
            self.assertEqual(Path(res['candidate_path']).parent.parent, history_path.parent.resolve())
            self.assertEqual(Path(res['candidate_path']).read_text(encoding='utf-8'), RTL)

    def test_controller_custom_adapter_feedback_and_duplicate(self):
        from unittest.mock import patch
        from src.controller.loop import Controller
        from src.optimization import optimize
        import src.optimization.optimizer as opt_mod

        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            p = root / 'gold.v'
            p.write_text(RTL, encoding='utf-8')
            history_path = root / 'custom_run' / 'history.jsonl'
            prompts = []

            def fake_llm(prompt, **kw):
                prompts.append(prompt)
                if len(prompts) == 1:
                    return {'rtl': RTL.replace('a & b', 'b & a'), 'strategy': 'commute'}, {'total_tokens': 15}
                return {'rtl': RTL.replace('a & b', 'b & a'), 'strategy': 'repeat'}, {'total_tokens': 12}

            with patch.object(opt_mod, '_load_default_envs', lambda: None), \
                 patch.dict('os.environ', {'YOSYS_BIN': '__missing_yosys__'}), \
                 patch.object(opt_mod, 'llm_generate', fake_llm):
                r1 = optimize(
                    current_rtl=str(p),
                    feedback=None,
                    context={'top': 'unit', 'constraints': {'delay_limit': 10}},
                    history_path=str(history_path),
                    backend='custom',
                )
                self.assertEqual(r1['status'], 'success')
                self.assertFalse(r1['is_mock'])
                self.assertFalse(r1['is_duplicate'])
                self.assertTrue(history_path.is_file())

                fb = {
                    'repair': True,
                    'reference_rtl': RTL,
                    'candidate_id': r1['run_id'],
                    'verify': {'status': 'failed', 'equivalent': False, 'error_type': 'not_equivalent', 'error_log': 'cex'},
                    'evaluate': {'status': 'success', 'area': 10.0, 'delay': 3, 'timing_met': True, 'cell_area': {'AND2_X1': 10.0}},
                    'baseline': {'rtl': str(p), 'evaluate': {'area': 12.0, 'delay': 4}},
                }
                r2 = optimize(
                    current_rtl=r1['candidate_path'],
                    feedback=fb,
                    context={'top': 'unit', 'constraints': {'delay_limit': 10}},
                    history_path=str(history_path),
                    backend='custom',
                )
                self.assertEqual(r2['status'], 'failed')
                self.assertEqual(r2['error_type'], 'duplicate')
                self.assertTrue(r2['is_duplicate'])
                self.assertEqual(r2['duplicate_of'], r1['run_id'])
                self.assertIn('Mode: repair', prompts[1])
                self.assertIn('Verified reference RTL:', prompts[1])
                self.assertIn('AND2_X1', prompts[1])
                self.assertIn('"delay_limit": 10', prompts[1])

                hist_lines = [json.loads(line) for line in history_path.read_text(encoding='utf-8').splitlines() if line.strip()]
                self.assertEqual(hist_lines[0]['area'], 10.0)
                self.assertFalse(hist_lines[0]['equivalent'])
                self.assertIsNotNone(hist_lines[0]['gain'])

                decision, reason = Controller._decide(None, None, None, False)
                self.assertEqual(decision, 'unverified')
                self.assertTrue(reason)

    def test_rule_diversity_rotates_strategy_id(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            p = root / 'gold.v'
            p.write_text(RTL, encoding='utf-8')
            calls = []

            def fake(prompt, **kw):
                calls.append(prompt)
                idx = len(calls)
                return {'rtl': f'module unit(input a,input b,output y); wire t{idx}; assign t{idx}=a&b; assign y=t{idx}; endmodule', 'strategy': f's{idx}'}, {'total_tokens': 10}

            o = Optimizer(root / 'out', yosys='__missing_yosys__', client=fake)
            r1 = o.optimize(p, {'top': 'unit', 'run_id': 'div'})
            r2 = o.optimize(p, {'top': 'unit', 'run_id': 'div'})
            self.assertEqual(r1['status'], 'success')
            self.assertEqual(r2['status'], 'success')
            self.assertNotEqual(r1['strategy_id'], r2['strategy_id'])

    def test_pipeline_register_heavy_prioritizes_pipeline_rules(self):
        with tempfile.TemporaryDirectory() as t:
            o = Optimizer(Path(t) / 'out', yosys='__missing_yosys__')
            profile = {'tags': ['register', 'add', 'arithmetic', 'pipeline'], 'ff_bits': 128}
            ranked = o._rank_rules(profile, history=[], scope='s', mode='explore', seq_ratio=0.77)
            self.assertIn(ranked[0][0], ('R21', 'R22', 'R18'))
            self.assertNotEqual(ranked[0][0], 'R19')

    def test_duplicate_recovery_retries_once_and_sums_tokens(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            p = root / 'gold.v'
            p.write_text(RTL, encoding='utf-8')
            calls = []

            def fake(prompt, **kw):
                calls.append(prompt)
                if len(calls) <= 2:
                    # 1st call succeeds, 2nd call returns duplicate, 3rd call (retry) recovers with novel RTL
                    rtl = RTL.replace('a & b', 'b & a')
                    u = {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}
                else:
                    rtl = 'module unit(input a,input b,output y); assign y = ~(~a | ~b); endmodule'
                    u = {'prompt_tokens': 20, 'completion_tokens': 7, 'total_tokens': 27}
                return {'rtl': rtl, 'strategy': f'c{len(calls)}'}, u

            o = Optimizer(root / 'out', yosys='__missing_yosys__', client=fake)
            r1 = o.optimize(p, {'top': 'unit', 'run_id': 'dup_rec'})
            self.assertEqual(r1['status'], 'success')
            r2 = o.optimize(p, {'top': 'unit', 'run_id': 'dup_rec'})
            self.assertEqual(r2['status'], 'success')
            self.assertFalse(r2['is_duplicate'])
            self.assertEqual(len(calls), 3)
            self.assertIn('CRITICAL: Previous attempt produced duplicate RTL', calls[2])
            self.assertEqual(r2['usage']['total_tokens'], 42)

    def test_parse_json_object_recovers_from_extra_data(self):
        from src.optimization.llm_client import _parse_json_object
        raw = '```json\n{"rtl": "module m; endmodule", "strategy": "ok"}\n```\nTrailing explanation text!'
        obj = _parse_json_object(raw)
        self.assertEqual(obj['rtl'], 'module m; endmodule')
        self.assertEqual(obj['strategy'], 'ok')

    def test_structural_hints_and_reasoner_routing(self):
        from src.optimization.analyzer import analyze
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            pipe_v = root / 'pipe.v'
            pipe_v.write_text(
                'module pipe(input clk, input [7:0] a, b, output reg [7:0] y);\n'
                '  reg [7:0] a_ff1, b_ff1, a_ff2, b_ff2;\n'
                '  always @(posedge clk) begin a_ff1 <= a; b_ff1 <= b; end\n'
                '  always @(posedge clk) begin a_ff2 <= a_ff1; b_ff2 <= b_ff1; y <= a_ff2 + b_ff2; end\n'
                'endmodule\n',
                encoding='utf-8',
            )
            prof = analyze(pipe_v, 'pipe', yosys='__missing_yosys__')
            self.assertTrue(any('operand_delay_chain' in h for h in prof['structural_hints']))

            calls = []

            def fake(prompt, **kw):
                calls.append((prompt, kw))
                return {'rtl': pipe_v.read_text().replace('a_ff2 + b_ff2', 'b_ff2 + a_ff2'), 'strategy': 'r'}, {'total_tokens': 25}

            o = Optimizer(root / 'out', yosys='__missing_yosys__', client=fake)
            res = o.optimize(pipe_v, {'top': 'pipe', 'use_reasoner': True})
            self.assertEqual(res['status'], 'success')
            self.assertEqual(calls[0][1].get('model'), 'deepseek-reasoner')
            self.assertGreaterEqual(calls[0][1].get('max_tokens'), 8192)
            self.assertIn('operand_delay_chain', calls[0][0])

    def test_auto_interface_and_verilog_fallback_parser(self):
        from src.optimization.llm_client import _parse_default_interface, _parse_json_object
        routes = (
            '0.0.0.0/1 via 172.19.0.2 dev eth3 proto kernel metric 1\n'
            'default via 10.11.32.254 dev eth1 proto kernel metric 35 onlink\n'
            'default via 192.168.1.1 dev tun0 metric 5\n'
            '128.0.0.0/1 via 172.19.0.2 dev eth3 proto kernel metric 1\n'
        )
        self.assertEqual(_parse_default_interface(routes), 'eth1')

        raw_fence = 'Here is the optimized RTL:\n```verilog\nmodule m(input a, output y); assign y = a; endmodule\n```\n'
        obj = _parse_json_object(raw_fence)
        self.assertIn('module m', obj['rtl'])
        self.assertIn('endmodule', obj['rtl'])

        # Truncated/broken JSON with escaped newlines inside `"rtl": "..."`
        broken_json = '{"strategy": "cut", "rtl": "module m(input a, output y);\\n  assign y = a;\\nendmodule\\n'
        obj2 = _parse_json_object(broken_json)
        self.assertIn('\n  assign y = a;\nendmodule', obj2['rtl'])

    def test_semantic_contracts_and_counterexample_diagnosis(self):
        from src.optimization.analyzer import analyze
        from src.optimization.optimizer import _summarize_counterexample
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'partial_rst.v'
            p.write_text(
                'module stack_t(input clk, input Rst, input EN, input [3:0] d, output reg EMPTY, output reg FULL, output reg [3:0] q);\n'
                '  reg [2:0] SP;\n'
                '  always @(posedge clk) begin\n'
                '    if (EN) begin\n'
                '      if (Rst == 1) begin\n'
                '        SP = 3\'d4;\n'
                '        EMPTY = 1\'b1;\n'
                '        q = 4\'h0;\n'
                '      end else begin\n'
                '        FULL = (SP == 0);\n'
                '        EMPTY = SP[2];\n'
                '        q = 4\'hx;\n'
                '      end\n'
                '    end\n'
                '  end\n'
                'endmodule\n',
                encoding='utf-8',
            )
            prof = analyze(p, 'stack_t', yosys='__missing_yosys__')
            contracts = ' '.join(prof.get('semantic_contracts') or [])
            self.assertIn('sequential_blocking_assign', contracts)
            self.assertIn('partial_reset_registers', contracts)
            self.assertIn('FULL', contracts)
            self.assertIn('explicit_x_dont_care', contracts)

        diag = _summarize_counterexample({
            'equivalent': False,
            'error_log': 'counterexample found (step 4): gate_EMPTY=1(0x1), gate_FULL=0(0x0), gold_EMPTY=1(0x1), gold_FULL=1(0x1), in_EN=1(0x1), in_Rst=0(0x0)',
        })
        self.assertIn('step 4', diag)
        self.assertIn('FULL (candidate=0(0x0) vs golden=1(0x1))', diag)
        self.assertIn('EN=1(0x1)', diag)

    def test_partial_bit_read_regs_and_delay_polish_mode(self):
        from src.optimization.analyzer import analyze
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            p = root / 'div_seq.v'
            p.write_text(
                'module div_seq(input clk, input rst, input [7:0] a, b, output reg [7:0] y);\n'
                '  reg [7:0] a_save, b_save;\n'
                '  always @(posedge clk) begin\n'
                '    if (rst) begin a_save <= 0; b_save <= 0; y <= 0; end\n'
                '    else begin a_save <= a; b_save <= b; y <= (a_save[7] ^ b_save[7]) ? ~a : a; end\n'
                '  end\n'
                'endmodule\n',
                encoding='utf-8',
            )
            prof = analyze(p, 'div_seq', yosys='__missing_yosys__')
            hints = ' '.join(prof.get('structural_hints') or [])
            self.assertIn('partial_bit_read_registers', hints)
            self.assertIn('a_save[7]', hints)
            self.assertIn('b_save[7]', hints)

            captured = []

            def fake(prompt, **kw):
                captured.append(prompt)
                return {'rtl': p.read_text().replace('~a : a', '(~a) : a'), 'strategy': 'csa'}, {'total_tokens': 20}

            o = Optimizer(root / 'out', yosys='__missing_yosys__', client=fake)
            res = o.optimize(p, {'top': 'div_seq', 'delay_polish': True})
            self.assertEqual(res['status'], 'success')
            self.assertIn('Mode: delay_polish', captured[0])
            self.assertIn('COMPOUND DELAY POLISH INSTRUCTION', captured[0])
            self.assertIn(res['strategy_id'], ('R09', 'R04', 'R07'))
            # Slim prompt check: wide_cells should not bloat prompt JSON
            self.assertNotIn('wide_cells', captured[0])

    def test_dual_rescue_generates_primary_and_alt_candidate(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            p = root / 'gold.v'
            p.write_text(RTL, encoding='utf-8')
            calls = []

            def fake(prompt, **kw):
                calls.append(kw.get('temperature'))
                idx = len(calls)
                rtl = (
                    'module unit(input a,input b,output y); assign y = b & a; endmodule'
                    if idx == 1
                    else 'module unit(input a,input b,output y); assign y = ~(~a | ~b); endmodule'
                )
                return {'rtl': rtl, 'strategy': f'dual_{idx}'}, {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}

            o = Optimizer(root / 'out', yosys='__missing_yosys__', client=fake)
            res = o.optimize(p, {'top': 'unit', 'run_id': 'dr', 'dual_rescue': True})
            self.assertEqual(res['status'], 'success')
            self.assertTrue(res.get('dual_rescue'))
            self.assertEqual(res['usage']['total_tokens'], 30)
            self.assertIsInstance(res.get('alt_candidate'), dict)
            self.assertTrue(Path(res['alt_candidate']['candidate_path']).is_file())

    def test_hybrid_dual_rescue_splits_repair_and_fresh_explore(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            best_v = root / 'best.v'
            bad_v = root / 'bad.v'
            best_v.write_text(RTL, encoding='utf-8')
            bad_v.write_text('module unit(input a,input b,output y); assign y = a | b; endmodule', encoding='utf-8')
            prompts = []

            def fake(prompt, **kw):
                prompts.append(prompt)
                rtl = (
                    'module unit(input a,input b,output y); assign y = b & a; endmodule'
                    if 'Mode: repair' in prompt
                    else 'module unit(input a,input b,output y); assign y = ~(~a | ~b); endmodule'
                )
                return {'rtl': rtl, 'strategy': 'hybrid'}, {'total_tokens': 12}

            o = Optimizer(root / 'out', yosys='__missing_yosys__', client=fake)
            res = o.optimize(bad_v, {
                'top': 'unit',
                'run_id': 'hdr',
                'repair': True,
                'dual_rescue': True,
                'reference_rtl': RTL,
                'fresh_explore_rtl_path': str(best_v),
                'verify': {'status': 'failed', 'equivalent': False, 'error_log': 'cex'},
            })
            self.assertEqual(res['status'], 'success')
            self.assertEqual(len(prompts), 2)
            self.assertTrue(any('Mode: repair' in pr for pr in prompts))
            self.assertTrue(any('Mode: explore' in pr for pr in prompts))

    def test_cex_xor_bit_diff_prefix_cache_and_hidden_hints(self):
        from src.optimization.optimizer import _summarize_counterexample, build_prompt, RULES
        from src.optimization.analyzer import analyze

        # 1) Single-bit sign flip XOR diagnosis
        diag = _summarize_counterexample({
            'equivalent': False,
            'error_log': 'counterexample found: gate_c=-134217728(0xf8000000), gold_c=2013265920(0x78000000), in_a=1(0x1)',
        })
        self.assertIn('xor=0x80000000', diag)
        self.assertIn('ONLY bit [31] differs', diag)

        # 2) Static prefix invariant for KV cache hits across iterations
        prof = {'top': 'unit', 'tags': ['logic'], 'ff_count': 0, 'ff_bits': 0, 'structural_hints': [], 'semantic_contracts': []}
        p1 = build_prompt(RTL, prof, RULES[0], {'history': []}, 'explore')
        p2 = build_prompt(RTL, prof, RULES[1], {'history': [{'strategy_id': 'R01', 'status': 'ok'}]}, 'refine')
        marker = f'RTL:\n{RTL}\n\n'
        self.assertIn(marker, p1)
        self.assertEqual(p1.split(marker)[0], p2.split(marker)[0])

        # 3) New hidden-case structural hints (mul, fsm, wide_mux)
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            mul_v = root / 'mul.v'
            mul_v.write_text('module m(input [7:0] a, output [15:0] y); assign y = a * 8\'d13; endmodule\n', encoding='utf-8')
            fsm_v = root / 'fsm.v'
            fsm_v.write_text(
                'module f(input clk, input rst, input go, output reg [1:0] st);\n'
                'always @(posedge clk) begin if (rst) st <= 2\'d0; else case (st) 2\'d0: st <= go ? 2\'d1 : 2\'d0; default: st <= 2\'d0; endcase end\n'
                'endmodule\n',
                encoding='utf-8',
            )
            mux_v = root / 'mux.v'
            mux_v.write_text(
                'module x(input [5:0] r, output reg [2:0] g);\n'
                'always @(*) begin if (r[0]) g=0; else if (r[1]) g=1; else if (r[2]) g=2; else if (r[3]) g=3; else if (r[4]) g=4; else if (r[5]) g=5; else g=7; end\n'
                'endmodule\n',
                encoding='utf-8',
            )
            self.assertTrue(any(h.startswith('multiplier_or_mac:') for h in analyze(mul_v, yosys='__missing__')['structural_hints']))
            self.assertTrue(any(h.startswith('fsm_state_decode:') for h in analyze(fsm_v, yosys='__missing__')['structural_hints']))
            self.assertTrue(any(h.startswith('wide_mux_or_priority:') for h in analyze(mux_v, yosys='__missing__')['structural_hints']))

    def test_round12_csa_guard_baseline_hint_merge_and_refine_pointer_hint(self):
        from src.optimization.optimizer import build_prompt, RULES

        # 1) delay_polish includes exact-width CSA & off-critical-path area guardrail
        prof_dp = {'top': 'u', 'tags': ['add', 'register'], 'ff_count': 10, 'ff_bits': 10, 'structural_hints': [], 'semantic_contracts': []}
        p_dp = build_prompt(RTL, prof_dp, RULES[0], {'delay_polish': True}, 'delay_polish')
        self.assertIn('assign {lo_co, lo_sum}', p_dp)
        self.assertIn('NEVER use `(a+b) >> L`', p_dp)
        self.assertIn('off-critical-path', p_dp)

        # 2) unproven / timeout feedback injects FORMAL PROVABILITY FEEDBACK (and no negative-ROI one-hot pointer hint)
        prof_mem = {
            'top': 'lifo', 'tags': ['register', 'memory'], 'ff_count': 4, 'ff_bits': 16,
            'structural_hints': ['small_memory_or_x_output: Keep original flow.'],
            'semantic_contracts': [],
        }
        p_refine_lo = build_prompt(RTL, prof_mem, RULES[0], {'best_hw_score': 0.015}, 'refine')
        self.assertNotIn('OPTIONAL ADVANCED POINTER RECODING', p_refine_lo)
        self.assertNotIn('FORMAL PROVABILITY FEEDBACK', p_refine_lo)
        p_unproven = build_prompt(
            RTL, prof_dp, RULES[0],
            {'verify': {'status': 'error', 'equivalent': None, 'error_type': 'unproven'}},
            'refine',
        )
        self.assertIn('FORMAL PROVABILITY FEEDBACK', p_unproven)

        # 3) Baseline structural_hints preserved at low gain (<0.02) without mutating analysis_cache
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            gold_v = root / 'gold.v'
            cand_v = root / 'cand.v'
            gold_v.write_text(
                'module acc(input clk, input rst, input en, input [7:0] d, output reg [7:0] q);\n'
                'reg [1:0] cnt;\n'
                'always @(posedge clk) begin\n'
                '  if (rst) begin cnt <= 0; q <= 0; end\n'
                '  else if (en && cnt == 2\'d0) begin cnt <= cnt + 1\'b1; q <= d; end\n'
                '  else if (en) begin cnt <= cnt + 1\'b1; q <= q + d; end\n'
                'end\nendmodule\n',
                encoding='utf-8',
            )
            cand_v.write_text(
                'module acc(input clk, input rst, input en, input [7:0] d, output reg [7:0] q);\n'
                'reg [1:0] cnt;\n'
                'always @(posedge clk) begin\n'
                '  if (rst) begin cnt <= 0; q <= 0; end\n'
                '  else if (en) begin cnt <= cnt + 1\'b1; q <= (cnt == 0) ? d : q + d; end\n'
                'end\nendmodule\n',
                encoding='utf-8',
            )
            seen_prompts = []

            def fake(prompt, **kw):
                seen_prompts.append(prompt)
                return {
                    'rtl': 'module acc(input clk, input rst, input en, input [7:0] d, output reg [7:0] q); reg [1:0] cnt; always @(posedge clk) begin if (rst) begin cnt <= 0; q <= 0; end else if (en) begin cnt <= cnt + 1\'b1; q <= (&cnt) ? d : q + d; end end endmodule',
                    'strategy': 'keep_hint',
                }, {'total_tokens': 10}

            o = Optimizer(root / 'out', yosys='__missing_yosys__', client=fake)
            # First cache cand_v's own profile (no shared_enable_accumulator hint)
            orig_cand_prof = o.profile(cand_v, 'acc')
            self.assertFalse(any(h.startswith('shared_enable_accumulator:') for h in orig_cand_prof['structural_hints']))
            o.optimize(cand_v, {'top': 'acc', 'run_id': 'bh', 'golden_rtl': str(gold_v), 'best_hw_score': 0.0035})
            self.assertIn('shared_enable_accumulator:', seen_prompts[0])
            self.assertIn('pure counter test', seen_prompts[0])
            # analysis_cache entry for cand_v must NOT have been mutated!
            self.assertFalse(any(h.startswith('shared_enable_accumulator:') for h in o.profile(cand_v, 'acc')['structural_hints']))

if __name__=='__main__': unittest.main()
