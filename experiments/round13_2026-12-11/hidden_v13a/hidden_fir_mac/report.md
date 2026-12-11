# RTL 优化运行报告

- 用例：`hidden_fir_mac`  顶层：`hidden_fir_mac`  设计标识：`hidden_fir_mac`
- 候选生成后端：`custom`
- 停止原因：`max_iters`
- 延时约束：≤ 1.2671 ns
- 模型用量：调用 5 次，输入 7716 / 输出 3110 / 合计 10826 token

- 基线：{'rtl': 'experiments/round13_2026-12-11/hidden_benchmarks/hidden_fir_mac.v', 'evaluate': {'status': 'success', 'area': 647.178, 'area_unit': 'um^2', 'delay': 0.9386, 'delay_unit': 'ns', 'abc_delay_ps': 938.56, 'delay_ltp': 28, 'critical_path': {'start': 'd0 [1]', 'end': '$auto$maccmap.cc:240:synth$900.Y [11]', 'length': 28}, 'timing_met': True, 'cell_count': 436, 'cell_area': {'DFF_X1': 203.49, 'XNOR2_X1': 102.144, 'XOR2_X1': 82.992, 'AOI21_X1': 70.224, 'OAI21_X1': 50.008, 'NOR2_X1': 41.496, 'NAND2_X1': 19.95, 'AND2_X1': 18.088, 'INV_X1': 18.088, 'AOI211_X1': 14.63, 'NAND3_X1': 10.64, 'OR2_X1': 5.32, 'OR3_X1': 5.32, 'NOR3_X1': 3.192, 'AOI221_X1': 1.596}, 'seq_area': 203.49, 'seq_area_ratio': 0.3144, 'report_path': 'runs/hidden_v13a_2026-12-11/hidden_fir_mac/eval_reports/hidden_fir_mac_1796975588169.log', 'error_type': None, 'error_log': None, 'runtime': 0.3}}
- 最优：{'rtl': 'runs/hidden_v13a_2026-12-11/hidden_fir_mac/best.v', 'source': 'eb3ee435c77f48b0ab641ff7c1c99193', 'evaluate': {'status': 'success', 'area': 618.716, 'area_unit': 'um^2', 'delay': 0.7901, 'delay_unit': 'ns', 'abc_delay_ps': 790.1, 'delay_ltp': 27, 'critical_path': {'start': 'd0 [0]', 'end': '$auto$maccmap.cc:240:synth$866.Y [11]', 'length': 27}, 'timing_met': True, 'cell_count': 416, 'cell_area': {'DFF_X1': 203.49, 'XNOR2_X1': 110.124, 'AOI21_X1': 67.032, 'OAI21_X1': 59.584, 'XOR2_X1': 49.476, 'NOR2_X1': 25.536, 'INV_X1': 23.94, 'AND2_X1': 22.344, 'NAND2_X1': 16.758, 'AOI211_X1': 14.63, 'OR2_X1': 11.704, 'AND3_X1': 5.32, 'NOR3_X1': 3.192, 'OAI33_X1': 1.862, 'NOR4_X1': 1.33, 'OR3_X1': 1.33, 'NAND3_X1': 1.064}, 'seq_area': 203.49, 'seq_area_ratio': 0.3289, 'report_path': 'runs/hidden_v13a_2026-12-11/hidden_fir_mac/eval_reports/candidate_1796975888706.log', 'error_type': None, 'error_log': None, 'runtime': 0.18}, 'iteration': 5, 'hw_score': 0.069454}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 654b427ae80947baa446e3107a7860b4 | Replace constant multiplies with shift-add expressions and share the symmetric coefficient structure to cut area while preserving timing. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found (st |
| 2 | 860e26c02c1042159b5266ca4d11247a | Replace constant multiplies with shift-add CSD forms and balance the four-tap accumulation tree, keeping identical register/cycle semantics. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found (st |
| 3 | 467cbea557424ea3aa97d87a82b4d7d7 | Replace constant multiplies with shift-add expressions and balance the 4-term sum tree, preserving full 14-bit sum width and exact register/cycle behavior. | success | 否 | 否 | error | None | None | - | verify_error | 验证工具error，不算不等价 |
| 4 | f2284706d86a410e8ea71d7dd115a390 | Replace each constant multiply in-place with exact shift-add (3x=2x+x, 5x=4x+x) and keep original register boundaries and adder association. | success | 否 | 否 | success | 614.194 | 0.819 | +0.0637 | accepted | 综合收益提升至 +0.0637（面积 614.194，延时 0.819） |
| 5 | eb3ee435c77f48b0ab641ff7c1c99193 | Balance the 4-term FIR sum as a tree and share the common 3x multiply, while keeping the same registered I/O timing. | success | 否 | 否 | success | 618.716 | 0.7901 | +0.0695 | accepted | 综合收益提升至 +0.0695（面积 618.716，延时 0.7901） |
