# RTL 优化运行报告

- 用例：`hidden_prio_arbiter`  顶层：`hidden_prio_arbiter`  设计标识：`hidden_prio_arbiter`
- 候选生成后端：`custom`
- 停止原因：`no_improve`
- 延时约束：≤ 0.2924 ns
- 模型用量：调用 5 次，输入 8618 / 输出 4468 / 合计 13086 token

- 基线：{'rtl': 'experiments/round13_2026-12-11/hidden_benchmarks/hidden_prio_arbiter.v', 'evaluate': {'status': 'success', 'area': 36.974, 'area_unit': 'um^2', 'delay': 0.2166, 'delay_unit': 'ns', 'abc_delay_ps': 216.62, 'delay_ltp': 6, 'critical_path': {'start': 'req_i [7]', 'end': 'idx_o [0]', 'length': 6}, 'timing_met': True, 'cell_count': 40, 'cell_area': {'NOR2_X1': 7.98, 'INV_X1': 5.852, 'AOI211_X1': 5.32, 'OAI22_X1': 5.32, 'NOR4_X1': 2.66, 'OR3_X1': 2.66, 'OR2_X1': 2.128, 'NAND2_X1': 1.596, 'AOI22_X1': 1.33, 'NAND3_X1': 1.064, 'NOR3_X1': 1.064}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/hidden_v13a_2026-12-11/hidden_prio_arbiter/eval_reports/hidden_prio_arbiter_1796975900627.log', 'error_type': None, 'error_log': None, 'runtime': 0.14}}
- 最优：{'rtl': 'runs/hidden_v13a_2026-12-11/hidden_prio_arbiter/best.v', 'source': 'baseline', 'evaluate': {'status': 'success', 'area': 36.974, 'area_unit': 'um^2', 'delay': 0.2166, 'delay_unit': 'ns', 'abc_delay_ps': 216.62, 'delay_ltp': 6, 'critical_path': {'start': 'req_i [7]', 'end': 'idx_o [0]', 'length': 6}, 'timing_met': True, 'cell_count': 40, 'cell_area': {'NOR2_X1': 7.98, 'INV_X1': 5.852, 'AOI211_X1': 5.32, 'OAI22_X1': 5.32, 'NOR4_X1': 2.66, 'OR3_X1': 2.66, 'OR2_X1': 2.128, 'NAND2_X1': 1.596, 'AOI22_X1': 1.33, 'NAND3_X1': 1.064, 'NOR3_X1': 1.064}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/hidden_v13a_2026-12-11/hidden_prio_arbiter/eval_reports/hidden_prio_arbiter_1796975900627.log', 'error_type': None, 'error_log': None, 'runtime': 0.14}, 'iteration': 0, 'hw_score': 0.0}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | e0da54b507014c03b6604fd6bee6b7c9 | Replace priority if/else chain with parallel prefix-OR low-bit detection and one-hot decode to cut mux depth. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found: ga |
| 2 | a238ef55952547aa8377279d67a1093c | Replace buggy OR-tree priority encoder with a correct balanced binary priority tree sharing decode terms for grant, index, and any. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found: ga |
| 3 | 05043730302e4e77949cf5a65abae1aa | Replace priority if/else chain with parallel prefix-OR tree to compute higher-priority request presence, then derive one-hot grant, index, and any from balanced logic. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found: ga |
| 4 | 62ebe99335a7469ebe39cd37976eb0ba | Replace chained priority if/else with parallel prefix-OR priority encoding and one-hot grant via bit-select, preserving lowest-index-wins semantics exactly. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found: ga |
| 5 | 17e7d67366334af380810d971e328668 | Fix idx_o to encode the isolated grant bit position via a correct OR-reduction of shifted iso bits, matching the reference priority encoder. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found: ga |
