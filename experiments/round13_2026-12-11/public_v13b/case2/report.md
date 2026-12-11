# RTL 优化运行报告

- 用例：`case2`  顶层：`fp_rounding`  设计标识：`fp_rounding`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 1.1988 ns
- 模型用量：调用 4 次，输入 5626 / 输出 2960 / 合计 8586 token

- 基线：{'rtl': 'benchmarks/public/opti_cases/case2/rtl.v', 'evaluate': {'status': 'success', 'area': 89.642, 'area_unit': 'um^2', 'delay': 0.888, 'delay_unit': 'ns', 'abc_delay_ps': 887.96, 'delay_ltp': 29, 'critical_path': {'start': 'rnd_mode_i [1]', 'end': 'abs_rounded_o [23]', 'length': 29}, 'timing_met': True, 'cell_count': 79, 'cell_area': {'XNOR2_X1': 22.344, 'XOR2_X1': 12.768, 'NOR4_X1': 11.97, 'NOR2_X1': 9.576, 'INV_X1': 6.916, 'NAND4_X1': 6.65, 'NAND2_X1': 4.788, 'AND2_X1': 3.192, 'AOI21_X1': 3.192, 'NAND3_X1': 2.128, 'MUX2_X1': 1.862, 'OAI33_X1': 1.862, 'AOI211_X1': 1.33, 'NOR3_X1': 1.064}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/full_v13b_2026-12-11/case2/eval_reports/rtl_1796975419956.log', 'error_type': None, 'error_log': None, 'runtime': 0.17}}
- 最优：{'rtl': 'runs/full_v13b_2026-12-11/case2/best.v', 'source': '5d976131b1fe43a8ac14ff97b1c4ccdc', 'evaluate': {'status': 'success', 'area': 90.706, 'area_unit': 'um^2', 'delay': 0.6401, 'delay_unit': 'ns', 'abc_delay_ps': 640.09, 'delay_ltp': 19, 'critical_path': {'start': 'round_sticky_bits_i [0]', 'end': 'abs_rounded_o [23]', 'length': 19}, 'timing_met': True, 'cell_count': 77, 'cell_area': {'XNOR2_X1': 17.556, 'XOR2_X1': 14.364, 'NOR4_X1': 9.31, 'AOI21_X1': 7.448, 'NOR2_X1': 7.182, 'NAND4_X1': 6.65, 'NAND2_X1': 4.788, 'AND3_X1': 3.99, 'INV_X1': 3.724, 'AND2_X1': 3.192, 'NAND3_X1': 3.192, 'OR3_X1': 2.66, 'AND4_X1': 1.596, 'OR4_X1': 1.596, 'AOI211_X1': 1.33, 'NOR3_X1': 1.064, 'OAI21_X1': 1.064}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/full_v13b_2026-12-11/case2/eval_reports/candidate_1796975428167.log', 'error_type': None, 'error_log': None, 'runtime': 0.16}, 'iteration': 3, 'hw_score': 0.077815}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 9017a8367da441059630cab7ad89cc95 | Precompute wide increment in parallel with round_up decode, then final MUX; simplify exact_zero and sign logic. | success | 否 | 否 | success | 89.376 | 0.8649 | +0.0093 | accepted | 综合收益提升至 +0.0093（面积 89.376，延时 0.8649） |
| 2 | 6082bf012f8a4053845a3c730fdfc8b2 | Factor round_up decode into shared terms and precompute increment in parallel, selecting via final mux to shorten critical path. | success | 否 | 否 | success | 89.11 | 0.8847 | +0.0041 | rejected_metric | 综合收益 +0.0041 未优于当前最优 +0.0093 |
| 3 | 5d976131b1fe43a8ac14ff97b1c4ccdc | Precompute round_up via parallel one-hot mode decode and use carry-select split incrementer for the final mux, breaking abs_value_i[0] to output critical path. | success | 否 | 否 | success | 90.706 | 0.6401 | +0.0778 | accepted | 综合收益提升至 +0.0778（面积 90.706，延时 0.6401） |
| 4 | 25ce1b4d7b934505a9ad69a108cceffa | Replace carry-select incrementer with shared carry-lookahead increment and simplify zero-check via OR-reduction, reusing the incrementer carry for exact_zero detection. | success | 否 | 否 | success | 89.11 | 0.8847 | +0.0041 | rejected_metric | 综合收益 +0.0041 未优于当前最优 +0.0778 |
