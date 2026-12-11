# RTL 优化运行报告

- 用例：`hidden_fsm_ctrl`  顶层：`hidden_fsm_ctrl`  设计标识：`hidden_fsm_ctrl`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 0.5682 ns
- 模型用量：调用 3 次，输入 5193 / 输出 2715 / 合计 7908 token

- 基线：{'rtl': 'experiments/round13_2026-12-11/hidden_benchmarks/hidden_fsm_ctrl.v', 'evaluate': {'status': 'success', 'area': 132.202, 'area_unit': 'um^2', 'delay': 0.4209, 'delay_unit': 'ns', 'abc_delay_ps': 420.85, 'delay_ltp': 8, 'critical_path': {'start': 'rem_o [5]', 'end': 'cnt[7:0] [6]', 'length': 8}, 'timing_met': True, 'cell_count': 71, 'cell_area': {'DFFR_X1': 69.16, 'OAI21_X1': 12.768, 'AOI22_X1': 6.65, 'NOR2_X1': 6.384, 'AOI21_X1': 5.32, 'DFFS_X1': 5.32, 'INV_X1': 4.788, 'NAND2_X1': 3.99, 'AOI221_X1': 3.192, 'OR4_X1': 3.192, 'NOR3_X1': 2.128, 'XNOR2_X1': 1.596, 'XOR2_X1': 1.596, 'AND3_X1': 1.33, 'NOR4_X1': 1.33, 'OAI22_X1': 1.33, 'AND2_X1': 1.064, 'OR2_X1': 1.064}, 'seq_area': 74.48, 'seq_area_ratio': 0.5634, 'report_path': 'runs/hidden_v13a_2026-12-11/hidden_fsm_ctrl/eval_reports/hidden_fsm_ctrl_1796975889047.log', 'error_type': None, 'error_log': None, 'runtime': 0.16}}
- 最优：{'rtl': 'runs/hidden_v13a_2026-12-11/hidden_fsm_ctrl/best.v', 'source': 'f5ef9efdfccb4d4eb145866df33be375', 'evaluate': {'status': 'success', 'area': 133.798, 'area_unit': 'um^2', 'delay': 0.3171, 'delay_unit': 'ns', 'abc_delay_ps': 317.09, 'delay_ltp': 10, 'critical_path': {'start': 'cnt [1]', 'end': 'cnt[7:0] [6]', 'length': 10}, 'timing_met': True, 'cell_count': 71, 'cell_area': {'DFFR_X1': 69.16, 'OAI21_X1': 10.64, 'NAND2_X1': 9.576, 'AOI22_X1': 5.32, 'DFFS_X1': 5.32, 'AOI222_X1': 4.256, 'NOR2_X1': 3.99, 'MUX2_X1': 3.724, 'AOI21_X1': 3.192, 'INV_X1': 3.192, 'NOR3_X1': 3.192, 'OR2_X1': 3.192, 'OR4_X1': 3.192, 'NAND3_X1': 2.128, 'NOR4_X1': 1.33, 'OR3_X1': 1.33, 'AND2_X1': 1.064}, 'seq_area': 74.48, 'seq_area_ratio': 0.5567, 'report_path': 'runs/hidden_v13a_2026-12-11/hidden_fsm_ctrl/eval_reports/candidate_1796975892144.log', 'error_type': None, 'error_log': None, 'runtime': 0.15}, 'iteration': 1, 'hw_score': 0.067948}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | f5ef9efdfccb4d4eb145866df33be375 | Merge LOAD/RUN arms and share cnt-1/rem_o datapath to cut mux and subtractor cells. | success | 否 | 否 | success | 133.798 | 0.3171 | +0.0679 | accepted | 综合收益提升至 +0.0679（面积 133.798，延时 0.3171） |
| 2 | 72bd3963e7624704a102ae41c31d5852 | Merge state/cnt/rem control into a single shared next-value datapath with one counter decrement and unified load/mux, eliminating duplicated case-arm logic. | success | 否 | 否 | success | 130.872 | 0.3813 | +0.0333 | rejected_metric | 综合收益 +0.0333 未优于当前最优 +0.0679 |
| 3 | ea3e168d1bbb4953b52fc751ff4ccb85 | Retime by removing cnt register (derive rem_o from a single down-counter with shared enable), factor LOAD/RUN into one arm and simplify state decode to reduce mux/compare cells. | success | 否 | 否 | success | 131.404 | 0.3932 | +0.0228 | rejected_metric | 综合收益 +0.0228 未优于当前最优 +0.0679 |
