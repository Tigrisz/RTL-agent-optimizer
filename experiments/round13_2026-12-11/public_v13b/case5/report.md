# RTL 优化运行报告

- 用例：`case5`  顶层：`verified_accu`  设计标识：`verified_accu`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 0.5214 ns
- 模型用量：调用 3 次，输入 3385 / 输出 1282 / 合计 4667 token

- 基线：{'rtl': 'benchmarks/public/opti_cases/case5/rtl.v', 'evaluate': {'status': 'success', 'area': 158.004, 'area_unit': 'um^2', 'delay': 0.3862, 'delay_unit': 'ns', 'abc_delay_ps': 386.21, 'delay_ltp': 18, 'critical_path': {'start': 'data_in [1]', 'end': 'data_out[9:0] [9]', 'length': 18}, 'timing_met': True, 'cell_count': 89, 'cell_area': {'DFFR_X1': 69.16, 'MUX2_X1': 14.896, 'XOR2_X1': 12.768, 'NAND2_X1': 8.778, 'AOI21_X1': 8.512, 'XNOR2_X1': 7.98, 'OAI21_X1': 6.384, 'OR2_X1': 5.32, 'NOR2_X1': 4.788, 'AND2_X1': 4.256, 'NOR3_X1': 3.192, 'INV_X1': 2.66, 'OR3_X1': 2.66, 'AOI221_X1': 1.596, 'AOI211_X1': 1.33, 'NAND4_X1': 1.33, 'OAI211_X1': 1.33, 'NAND3_X1': 1.064}, 'seq_area': 69.16, 'seq_area_ratio': 0.4377, 'report_path': 'runs/full_v13b_2026-12-11/case5/eval_reports/rtl_1796975462016.log', 'error_type': None, 'error_log': None, 'runtime': 0.16}}
- 最优：{'rtl': 'runs/full_v13b_2026-12-11/case5/best.v', 'source': 'cc56cd8479be480d87def19c3352f7ee', 'evaluate': {'status': 'success', 'area': 150.556, 'area_unit': 'um^2', 'delay': 0.341, 'delay_unit': 'ns', 'abc_delay_ps': 341.04, 'delay_ltp': 18, 'critical_path': {'start': 'data_in [1]', 'end': '$runs/full_v13b_2026-12-11/case5/cc56cd8479be480d87def19c3352f7ee/candidate.v:29$ternary$776_Y [9]', 'length': 18}, 'timing_met': True, 'cell_count': 85, 'cell_area': {'DFFR_X1': 69.16, 'NAND2_X1': 11.172, 'XNOR2_X1': 11.172, 'XOR2_X1': 11.172, 'OAI21_X1': 7.448, 'AOI22_X1': 6.65, 'AND2_X1': 5.32, 'AOI21_X1': 5.32, 'NAND3_X1': 4.256, 'OR2_X1': 4.256, 'NOR2_X1': 3.192, 'OAI22_X1': 2.66, 'MUX2_X1': 1.862, 'AND4_X1': 1.596, 'INV_X1': 1.596, 'OAI211_X1': 1.33, 'OR3_X1': 1.33, 'NOR3_X1': 1.064}, 'seq_area': 69.16, 'seq_area_ratio': 0.4594, 'report_path': 'runs/full_v13b_2026-12-11/case5/eval_reports/candidate_1796975464685.log', 'error_type': None, 'error_log': None, 'runtime': 0.15}, 'iteration': 1, 'hw_score': 0.05868}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | cc56cd8479be480d87def19c3352f7ee | Share enable guard, precompute sum_next after adder, use natural wrap counter, remove dead data_out_reg. | success | 否 | 否 | success | 150.556 | 0.341 | +0.0587 | accepted | 综合收益提升至 +0.0587（面积 150.556，延时 0.341） |
| 2 | 050e77eb20b1462d9a0d9fd24adf79fc | Precompute widened partial sum and register it alongside a delayed valid, replacing the ternary mux and separate count/valid logic with a single pipeline register and small control. | success | 否 | 否 | success | 150.556 | 0.341 | +0.0587 | rejected_metric | 综合收益 +0.0587 未优于当前最优 +0.0587 |
| 3 | 2d30772c8fe447268c768fd92afc35f2 | Replace the 2-bit counter+add_cnt/end_cnt logic with a one-hot 4-phase shift enable and move the first-cycle mux ahead of the adder to shorten the data path while preserving all cycle behavior. | success | 否 | 否 | success | 159.6 | 0.3677 | +0.0093 | rejected_metric | 综合收益 +0.0093 未优于当前最优 +0.0587 |
