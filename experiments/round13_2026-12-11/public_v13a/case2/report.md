# RTL 优化运行报告

- 用例：`case2`  顶层：`fp_rounding`  设计标识：`fp_rounding`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 1.1988 ns
- 模型用量：调用 3 次，输入 5159 / 输出 2683 / 合计 7842 token

- 基线：{'rtl': 'benchmarks/public/opti_cases/case2/rtl.v', 'evaluate': {'status': 'success', 'area': 89.642, 'area_unit': 'um^2', 'delay': 0.888, 'delay_unit': 'ns', 'abc_delay_ps': 887.96, 'delay_ltp': 29, 'critical_path': {'start': 'rnd_mode_i [1]', 'end': 'abs_rounded_o [23]', 'length': 29}, 'timing_met': True, 'cell_count': 79, 'cell_area': {'XNOR2_X1': 22.344, 'XOR2_X1': 12.768, 'NOR4_X1': 11.97, 'NOR2_X1': 9.576, 'INV_X1': 6.916, 'NAND4_X1': 6.65, 'NAND2_X1': 4.788, 'AND2_X1': 3.192, 'AOI21_X1': 3.192, 'NAND3_X1': 2.128, 'MUX2_X1': 1.862, 'OAI33_X1': 1.862, 'AOI211_X1': 1.33, 'NOR3_X1': 1.064}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/full_v13a_2026-12-11/case2/eval_reports/rtl_1796975291657.log', 'error_type': None, 'error_log': None, 'runtime': 0.16}}
- 最优：{'rtl': 'runs/full_v13a_2026-12-11/case2/best.v', 'source': '616b528d54ca4042bb66435b95e51dac', 'evaluate': {'status': 'success', 'area': 90.44, 'area_unit': 'um^2', 'delay': 0.6385, 'delay_unit': 'ns', 'abc_delay_ps': 638.51, 'delay_ltp': 13, 'critical_path': {'start': 'abs_value_i [9]', 'end': 'abs_rounded_o [23]', 'length': 13}, 'timing_met': True, 'cell_count': 76, 'cell_area': {'XNOR2_X1': 20.748, 'XOR2_X1': 12.768, 'NOR4_X1': 10.64, 'AOI21_X1': 6.384, 'NOR2_X1': 6.384, 'NAND4_X1': 5.32, 'AND4_X1': 4.788, 'AND2_X1': 4.256, 'INV_X1': 4.256, 'NAND2_X1': 3.99, 'NOR3_X1': 3.192, 'NAND3_X1': 2.128, 'MUX2_X1': 1.862, 'OAI211_X1': 1.33, 'OR3_X1': 1.33, 'OAI21_X1': 1.064}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/full_v13a_2026-12-11/case2/eval_reports/candidate_1796975297234.log', 'error_type': None, 'error_log': None, 'runtime': 0.16}, 'iteration': 2, 'hw_score': 0.07984}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | f696322572844225999614bf8e3aab4f | Share sticky-OR and sign terms, precompute increment in parallel with round_up decode, final mux select. | success | 否 | 否 | success | 89.642 | 0.7721 | +0.0392 | accepted | 综合收益提升至 +0.0392（面积 89.642，延时 0.7721） |
| 2 | 616b528d54ca4042bb66435b95e51dac | Precompute round_up via parallel one-hot mode decode and shared sticky/sign terms, then use carry-select increment before final mux to shorten critical path. | success | 否 | 否 | success | 90.44 | 0.6385 | +0.0798 | accepted | 综合收益提升至 +0.0798（面积 90.44，延时 0.6385） |
| 3 | 027c8d5b38e1422f9dceacb8724cc1a0 | Factor round_up into a shared sticky/msb decision tree and split the incrementer into low-bit carry generation with early lookahead so the mux select no longer waits on a full ripple. | success | 否 | 否 | success | 90.44 | 0.6385 | +0.0798 | rejected_metric | 综合收益 +0.0798 未优于当前最优 +0.0798 |
