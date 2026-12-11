# RTL 优化运行报告

- 用例：`case5`  顶层：`verified_accu`  设计标识：`verified_accu`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 0.5214 ns
- 模型用量：调用 4 次，输入 5419 / 输出 1817 / 合计 7236 token

- 基线：{'rtl': 'benchmarks/public/opti_cases/case5/rtl.v', 'evaluate': {'status': 'success', 'area': 158.004, 'area_unit': 'um^2', 'delay': 0.3862, 'delay_unit': 'ns', 'abc_delay_ps': 386.21, 'delay_ltp': 18, 'critical_path': {'start': 'data_in [1]', 'end': 'data_out[9:0] [9]', 'length': 18}, 'timing_met': True, 'cell_count': 89, 'cell_area': {'DFFR_X1': 69.16, 'MUX2_X1': 14.896, 'XOR2_X1': 12.768, 'NAND2_X1': 8.778, 'AOI21_X1': 8.512, 'XNOR2_X1': 7.98, 'OAI21_X1': 6.384, 'OR2_X1': 5.32, 'NOR2_X1': 4.788, 'AND2_X1': 4.256, 'NOR3_X1': 3.192, 'INV_X1': 2.66, 'OR3_X1': 2.66, 'AOI221_X1': 1.596, 'AOI211_X1': 1.33, 'NAND4_X1': 1.33, 'OAI211_X1': 1.33, 'NAND3_X1': 1.064}, 'seq_area': 69.16, 'seq_area_ratio': 0.4377, 'report_path': 'runs/full_v13a_2026-12-11/case5/eval_reports/rtl_1796975338453.log', 'error_type': None, 'error_log': None, 'runtime': 0.15}}
- 最优：{'rtl': 'runs/full_v13a_2026-12-11/case5/best.v', 'source': 'f07c66bb0d3b44fa94732df16c27da89', 'evaluate': {'status': 'success', 'area': 150.556, 'area_unit': 'um^2', 'delay': 0.341, 'delay_unit': 'ns', 'abc_delay_ps': 341.04, 'delay_ltp': 18, 'critical_path': {'start': 'data_in [1]', 'end': 'sum_next [9]', 'length': 18}, 'timing_met': True, 'cell_count': 85, 'cell_area': {'DFFR_X1': 69.16, 'NAND2_X1': 11.172, 'XNOR2_X1': 11.172, 'XOR2_X1': 11.172, 'OAI21_X1': 7.448, 'AOI22_X1': 6.65, 'AND2_X1': 5.32, 'AOI21_X1': 5.32, 'NAND3_X1': 4.256, 'OR2_X1': 4.256, 'NOR2_X1': 3.192, 'OAI22_X1': 2.66, 'MUX2_X1': 1.862, 'AND4_X1': 1.596, 'INV_X1': 1.596, 'OAI211_X1': 1.33, 'OR3_X1': 1.33, 'NOR3_X1': 1.064}, 'seq_area': 69.16, 'seq_area_ratio': 0.4594, 'report_path': 'runs/full_v13a_2026-12-11/case5/eval_reports/candidate_1796975344070.log', 'error_type': None, 'error_log': None, 'runtime': 0.15}, 'iteration': 2, 'hw_score': 0.05868}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 6b753949c40e4f2886623b0708ff4fa9 | Merge duplicated accumulators, share enable, precompute sum_next after adder, natural 2-bit counter wrap. | success | 否 | 否 | success | 150.556 | 0.4176 | -0.0008 | rejected_metric | 综合收益 -0.0008 未优于当前最优 +0.0000 |
| 2 | f07c66bb0d3b44fa94732df16c27da89 | Merge duplicate data_out/data_out_reg accumulators into one register, factor shared enable, and precompute sum_next after adder with 2:1 mux. | success | 否 | 否 | success | 150.556 | 0.341 | +0.0587 | accepted | 综合收益提升至 +0.0587（面积 150.556，延时 0.341） |
| 3 | bf203775b7f9473f855af9ad94f1f366 | Replace 2-bit count with 1-bit phase toggle and merge valid_out into a single registered flag, simplifying control logic and shortening the accumulator mux path. | success | 否 | 否 | failed | None | None | - | rejected_verify | not_equivalent: counterexample found (st |
| 4 | 8fba6e39545048cdb59b1c04b58fe488 | Replace 1-bit phase toggle with 2-bit count register matching reference semantics, keeping same add/end/first logic to restore valid_out timing exactly. | success | 否 | 否 | success | 150.556 | 0.341 | +0.0587 | rejected_metric | 综合收益 +0.0587 未优于当前最优 +0.0587 |
