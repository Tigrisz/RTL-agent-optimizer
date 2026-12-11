# RTL 优化运行报告

- 用例：`hidden_prio_arbiter`  顶层：`hidden_prio_arbiter`  设计标识：`hidden_prio_arbiter`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 0.2924 ns
- 模型用量：调用 4 次，输入 5782 / 输出 2516 / 合计 8298 token

- 基线：{'rtl': 'experiments/round13_2026-12-11/hidden_benchmarks/hidden_prio_arbiter.v', 'evaluate': {'status': 'success', 'area': 36.974, 'area_unit': 'um^2', 'delay': 0.2166, 'delay_unit': 'ns', 'abc_delay_ps': 216.62, 'delay_ltp': 6, 'critical_path': {'start': 'req_i [7]', 'end': 'idx_o [0]', 'length': 6}, 'timing_met': True, 'cell_count': 40, 'cell_area': {'NOR2_X1': 7.98, 'INV_X1': 5.852, 'AOI211_X1': 5.32, 'OAI22_X1': 5.32, 'NOR4_X1': 2.66, 'OR3_X1': 2.66, 'OR2_X1': 2.128, 'NAND2_X1': 1.596, 'AOI22_X1': 1.33, 'NAND3_X1': 1.064, 'NOR3_X1': 1.064}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/hidden_v13b_2026-12-11/hidden_prio_arbiter/eval_reports/hidden_prio_arbiter_1796976201664.log', 'error_type': None, 'error_log': None, 'runtime': 0.14}}
- 最优：{'rtl': 'runs/hidden_v13b_2026-12-11/hidden_prio_arbiter/best.v', 'source': 'de78cdfd921249109cc1cc3a139d0ce9', 'evaluate': {'status': 'success', 'area': 33.782, 'area_unit': 'um^2', 'delay': 0.225, 'delay_unit': 'ns', 'abc_delay_ps': 225.01, 'delay_ltp': 8, 'critical_path': {'start': 'req_i [1]', 'end': 'idx_o [1]', 'length': 8}, 'timing_met': True, 'cell_count': 34, 'cell_area': {'INV_X1': 6.384, 'AOI211_X1': 3.99, 'AND2_X1': 3.192, 'AND4_X1': 3.192, 'OR4_X1': 3.192, 'AND3_X1': 2.66, 'AOI22_X1': 2.66, 'NAND2_X1': 2.394, 'AOI222_X1': 2.128, 'NOR3_X1': 2.128, 'NAND3_X1': 1.064, 'NOR2_X1': 0.798}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/hidden_v13b_2026-12-11/hidden_prio_arbiter/eval_reports/candidate_1796976205838.log', 'error_type': None, 'error_log': None, 'runtime': 0.14}, 'iteration': 1, 'hw_score': 0.031531}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | de78cdfd921249109cc1cc3a139d0ce9 | Replace priority if-else chain with parallel prefix low-bit computation and one-hot decode to shorten critical path. | success | 否 | 否 | success | 33.782 | 0.225 | +0.0315 | accepted | 综合收益提升至 +0.0315（面积 33.782，延时 0.225） |
| 2 | eb228f0f355d4123802580e224a8a35f | Replace deep priority chain with balanced binary-tree lowest-set-bit selection using shared prefix subexpressions. | success | 否 | 否 | success | 31.388 | 0.2684 | +0.0038 | rejected_metric | 综合收益 +0.0038 未优于当前最优 +0.0315 |
| 3 | c5c3cf35c4824a6f91cb3c47949b549c | Parallel prefix with balanced binary index decode using disjoint bit-pair selects to shorten idx_o critical path. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found: ga |
| 4 | 10f0391461494f7eaed39ead9f5fe686 | Compute one-hot grant via prefix AND, then derive idx with a balanced OR-reduction tree instead of the buggy conditional mux decode. | success | 否 | 否 | success | 33.782 | 0.2523 | -0.0063 | rejected_metric | 综合收益 -0.0063 未优于当前最优 +0.0315 |
