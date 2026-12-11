# RTL 优化运行报告

- 用例：`hidden_fsm_ctrl`  顶层：`hidden_fsm_ctrl`  设计标识：`hidden_fsm_ctrl`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 0.5682 ns
- 模型用量：调用 5 次，输入 8515 / 输出 4068 / 合计 12583 token

- 基线：{'rtl': 'experiments/round13_2026-12-11/hidden_benchmarks/hidden_fsm_ctrl.v', 'evaluate': {'status': 'success', 'area': 132.202, 'area_unit': 'um^2', 'delay': 0.4209, 'delay_unit': 'ns', 'abc_delay_ps': 420.85, 'delay_ltp': 8, 'critical_path': {'start': 'rem_o [5]', 'end': 'cnt[7:0] [6]', 'length': 8}, 'timing_met': True, 'cell_count': 71, 'cell_area': {'DFFR_X1': 69.16, 'OAI21_X1': 12.768, 'AOI22_X1': 6.65, 'NOR2_X1': 6.384, 'AOI21_X1': 5.32, 'DFFS_X1': 5.32, 'INV_X1': 4.788, 'NAND2_X1': 3.99, 'AOI221_X1': 3.192, 'OR4_X1': 3.192, 'NOR3_X1': 2.128, 'XNOR2_X1': 1.596, 'XOR2_X1': 1.596, 'AND3_X1': 1.33, 'NOR4_X1': 1.33, 'OAI22_X1': 1.33, 'AND2_X1': 1.064, 'OR2_X1': 1.064}, 'seq_area': 74.48, 'seq_area_ratio': 0.5634, 'report_path': 'runs/hidden_v13b_2026-12-11/hidden_fsm_ctrl/eval_reports/hidden_fsm_ctrl_1796976165124.log', 'error_type': None, 'error_log': None, 'runtime': 0.16}}
- 最优：{'rtl': 'runs/hidden_v13b_2026-12-11/hidden_fsm_ctrl/best.v', 'source': '74b6228d7b7547f5b9a6a366aa1e3c0f', 'evaluate': {'status': 'success', 'area': 131.404, 'area_unit': 'um^2', 'delay': 0.362, 'delay_unit': 'ns', 'abc_delay_ps': 361.98, 'delay_ltp': 9, 'critical_path': {'start': 'rem_o [1]', 'end': 'cnt[7:0] [7]', 'length': 9}, 'timing_met': True, 'cell_count': 71, 'cell_area': {'DFFR_X1': 69.16, 'OAI21_X1': 8.512, 'AOI22_X1': 6.65, 'NAND2_X1': 5.586, 'AOI21_X1': 5.32, 'DFFS_X1': 5.32, 'INV_X1': 4.788, 'NOR2_X1': 3.99, 'NAND3_X1': 3.192, 'NOR3_X1': 3.192, 'OR4_X1': 3.192, 'OAI211_X1': 2.66, 'AND2_X1': 2.128, 'OR2_X1': 2.128, 'XOR2_X1': 1.596, 'AND3_X1': 1.33, 'AOI211_X1': 1.33, 'NOR4_X1': 1.33}, 'seq_area': 74.48, 'seq_area_ratio': 0.5668, 'report_path': 'runs/hidden_v13b_2026-12-11/hidden_fsm_ctrl/eval_reports/candidate_1796976187873.log', 'error_type': None, 'error_log': None, 'runtime': 0.16}, 'iteration': 3, 'hw_score': 0.045}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 750b9fe1915a4aefaad950bcd0c88c97 | Merge LOAD/RUN arms and share cnt-1/zero-compare subexpressions to cut mux/compare cells while preserving cycle behavior. | success | 否 | 否 | success | 135.66 | 0.4179 | -0.0109 | rejected_metric | 综合收益 -0.0109 未优于当前最优 +0.0000 |
| 2 | 279f6c964fa14b8bae7d283363f39728 | Merge LOAD/RUN into one decrementing state and share the ready/cnt==0 decode, removing duplicate case arms and the redundant state bit. | success | 否 | 否 | success | 132.734 | 0.4241 | -0.0043 | rejected_metric | 综合收益 -0.0043 未优于当前最优 +0.0000 |
| 3 | 74b6228d7b7547f5b9a6a366aa1e3c0f | Factor shared LOAD/RUN next-state and cnt/rem update logic, merge busy/done decode to reduce mux and compare cells. | success | 否 | 否 | success | 131.404 | 0.362 | +0.0450 | accepted | 综合收益提升至 +0.0450（面积 131.404，延时 0.362） |
| 4 | 9cdc1c9b40b74666bfe255d73d807b0d | Remove redundant cnt register by deriving rem_o and zero-detect directly from rem_o, eliminating duplicate 8-bit state and its subtractor path. | success | 否 | 否 | success | 132.202 | 0.386 | +0.0249 | rejected_metric | 综合收益 +0.0249 未优于当前最优 +0.0450 |
| 5 | 8835ce8d5946415db87a5882130700ba | Merge cnt into rem_o (single down-counter) and derive state/busy/done from a compact encoding to cut redundant registers and mux logic. | success | 否 | 否 | success | 132.202 | 0.386 | +0.0249 | rejected_metric | 综合收益 +0.0249 未优于当前最优 +0.0450 |
