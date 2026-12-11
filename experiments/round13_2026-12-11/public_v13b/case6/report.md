# RTL 优化运行报告

- 用例：`case6`  顶层：`LIFObuffer`  设计标识：`LIFObuffer`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 0.3387 ns
- 模型用量：调用 3 次，输入 4024 / 输出 1560 / 合计 5584 token

- 基线：{'rtl': 'benchmarks/public/opti_cases/case6/rtl.v', 'evaluate': {'status': 'success', 'area': 226.1, 'area_unit': 'um^2', 'delay': 0.2509, 'delay_unit': 'ns', 'abc_delay_ps': 250.9, 'delay_ltp': 10, 'critical_path': {'start': 'SP [0]', 'end': '$abc$2137$auto$simple.cc:230:make_patterns_logic$1652', 'length': 10}, 'timing_met': True, 'cell_count': 119, 'cell_area': {'DFF_X1': 113.05, 'MUX2_X1': 33.516, 'OAI21_X1': 11.704, 'NAND2_X1': 11.172, 'AOI21_X1': 8.512, 'AOI222_X1': 8.512, 'AND2_X1': 6.384, 'AND3_X1': 5.32, 'OAI22_X1': 5.32, 'NOR2_X1': 4.788, 'INV_X1': 4.256, 'NOR3_X1': 3.192, 'XNOR2_X1': 3.192, 'OAI211_X1': 2.66, 'OR2_X1': 2.128, 'AOI211_X1': 1.33, 'NAND3_X1': 1.064}, 'seq_area': 113.05, 'seq_area_ratio': 0.5, 'report_path': 'runs/full_v13b_2026-12-11/case6/eval_reports/rtl_1796975470463.log', 'error_type': None, 'error_log': None, 'runtime': 0.18}}
- 最优：{'rtl': 'runs/full_v13b_2026-12-11/case6/best.v', 'source': '2c9a3f745ae541b1b1bc6e9c3e20cb51', 'evaluate': {'status': 'success', 'area': 204.288, 'area_unit': 'um^2', 'delay': 0.2379, 'delay_unit': 'ns', 'abc_delay_ps': 237.85, 'delay_ltp': 7, 'critical_path': {'start': 'idx [0]', 'end': '$abc$1588$auto$simple.cc:230:make_patterns_logic$1260', 'length': 7}, 'timing_met': True, 'cell_count': 103, 'cell_area': {'DFF_X1': 108.528, 'MUX2_X1': 35.378, 'AND2_X1': 9.576, 'NAND2_X1': 9.576, 'OAI21_X1': 9.576, 'AOI222_X1': 8.512, 'AOI21_X1': 7.448, 'NOR2_X1': 4.788, 'INV_X1': 3.724, 'NAND3_X1': 2.128, 'OR2_X1': 2.128, 'XOR2_X1': 1.596, 'AOI211_X1': 1.33}, 'seq_area': 108.528, 'seq_area_ratio': 0.5312, 'report_path': 'runs/full_v13b_2026-12-11/case6/eval_reports/candidate_1796975478201.log', 'error_type': None, 'error_log': None, 'runtime': 0.17}, 'iteration': 2, 'hw_score': 0.063779}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 8b29a3192bbc4557ab457fe9d49509b0 | Remove unobservable clear-on-pop memory writes and simplify flag decode while preserving blocking order and partial reset. | success | 否 | 否 | success | 225.036 | 0.2281 | +0.0296 | accepted | 综合收益提升至 +0.0296（面积 225.036，延时 0.2281） |
| 2 | 2c9a3f745ae541b1b1bc6e9c3e20cb51 | Compress SP to 2-bit index plus 1-bit empty flag, removing 3-bit SP register and simplifying full/empty decode while preserving blocking order and partial-reset FULL retention. | success | 否 | 否 | success | 204.288 | 0.2379 | +0.0638 | accepted | 综合收益提升至 +0.0638（面积 204.288，延时 0.2379） |
| 3 | 1562bff2c7df4ded8739566c7be878e5 | Factor enable predicate into gated clock-enable structure while keeping single-block blocking semantics and partial-reset FULL retention. | success | 否 | 否 | success | 204.288 | 0.3359 | -0.0534 | rejected_metric | 综合收益 -0.0534 未优于当前最优 +0.0638 |
