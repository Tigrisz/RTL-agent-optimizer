# RTL 优化运行报告

- 用例：`case3`  顶层：`fixed_point_subtractor`  设计标识：`fixed_point_subtractor`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 1.6743 ns
- 模型用量：调用 3 次，输入 5053 / 输出 2310 / 合计 7363 token

- 基线：{'rtl': 'benchmarks/public/opti_cases/case3/rtl.v', 'evaluate': {'status': 'success', 'area': 434.644, 'area_unit': 'um^2', 'delay': 1.2402, 'delay_unit': 'ns', 'abc_delay_ps': 1240.17, 'delay_ltp': 62, 'critical_path': {'start': 'a [1]', 'end': 'c [31]', 'length': 62}, 'timing_met': True, 'cell_count': 378, 'cell_area': {'XNOR2_X1': 105.336, 'MUX2_X1': 48.412, 'XOR2_X1': 35.112, 'AOI21_X1': 34.048, 'NAND2_X1': 33.516, 'NOR2_X1': 33.516, 'OAI21_X1': 29.792, 'INV_X1': 22.876, 'AND2_X1': 19.152, 'OR2_X1': 14.896, 'OAI211_X1': 9.31, 'AND3_X1': 7.98, 'NAND4_X1': 6.65, 'NOR4_X1': 6.65, 'NAND3_X1': 6.384, 'NOR3_X1': 5.32, 'OR3_X1': 3.99, 'AOI221_X1': 3.192, 'AOI22_X1': 2.66, 'OAI221_X1': 1.596, 'OR4_X1': 1.596, 'AOI211_X1': 1.33, 'OAI22_X1': 1.33}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/full_v13b_2026-12-11/case3/eval_reports/rtl_1796975433434.log', 'error_type': None, 'error_log': None, 'runtime': 0.22}}
- 最优：{'rtl': 'runs/full_v13b_2026-12-11/case3/best.v', 'source': '1ce3acfcfb0e41d3897b69c7c3152ff5', 'evaluate': {'status': 'success', 'area': 437.304, 'area_unit': 'um^2', 'delay': 1.0534, 'delay_unit': 'ns', 'abc_delay_ps': 1053.42, 'delay_ltp': 44, 'critical_path': {'start': 'a [1]', 'end': 'c [30]', 'length': 44}, 'timing_met': True, 'cell_count': 395, 'cell_area': {'XNOR2_X1': 84.588, 'XOR2_X1': 54.264, 'OAI21_X1': 45.752, 'NOR2_X1': 42.294, 'NAND2_X1': 38.304, 'AOI21_X1': 34.048, 'INV_X1': 25.004, 'AOI22_X1': 17.29, 'MUX2_X1': 13.034, 'OR2_X1': 11.704, 'AND2_X1': 8.512, 'AOI211_X1': 7.98, 'OAI211_X1': 7.98, 'NOR4_X1': 6.65, 'NAND3_X1': 5.32, 'NAND4_X1': 5.32, 'OAI22_X1': 5.32, 'AND4_X1': 4.788, 'AOI221_X1': 4.788, 'OAI221_X1': 4.788, 'AND3_X1': 2.66, 'OR3_X1': 2.66, 'AOI222_X1': 2.128, 'NOR3_X1': 2.128}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/full_v13b_2026-12-11/case3/eval_reports/candidate_1796975435614.log', 'error_type': None, 'error_log': None, 'runtime': 0.24}, 'iteration': 1, 'hw_score': 0.042126}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1ce3acfcfb0e41d3897b69c7c3152ff5 | Share the single magnitude adder for all sign-mismatch branches and compute sign/zero via ZSA, keeping one subtractor for same-sign case. | success | 否 | 否 | success | 437.304 | 1.0534 | +0.0421 | accepted | 综合收益提升至 +0.0421（面积 437.304，延时 1.0534） |
| 2 | ac4349af2ae3470d95f2d0ed99663bc0 | Replace serial magnitude add/subtract with parallel 2-segment carry-select adders for sum and diff to shorten critical path. | success | 否 | 否 | success | 555.674 | 1.0147 | -0.0847 | rejected_metric | 面积 555.674 超过基线护栏上限 (478.108) |
| 3 | 005bebb1884c41e6b36e6bf86f233cd5 | Replace zero-detection XNOR-tree with carry-based zero flag from the subtractor, and share the adder/subtractor sign logic to cut area. | success | 否 | 否 | success | 425.068 | 1.1999 | +0.0208 | rejected_metric | 综合收益 +0.0208 未优于当前最优 +0.0421 |
