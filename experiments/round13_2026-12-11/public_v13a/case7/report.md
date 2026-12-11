# RTL 优化运行报告

- 用例：`case7`  顶层：`verified_adder_64bit`  设计标识：`verified_adder_64bit`
- 候选生成后端：`custom`
- 停止原因：`high_gain_converged`
- 延时约束：≤ 0.8903 ns
- 模型用量：调用 3 次，输入 13000 / 输出 9174 / 合计 22174 token

- 基线：{'rtl': 'benchmarks/public/opti_cases/case7/rtl.v', 'evaluate': {'status': 'success', 'area': 2470.608, 'area_unit': 'um^2', 'delay': 0.6595, 'delay_unit': 'ns', 'abc_delay_ps': 659.53, 'delay_ltp': 33, 'critical_path': {'start': 'a2_ff1 [0]', 'end': '$auto$alumacc.cc:578:replace_alu$977.CO [15]', 'length': 33}, 'timing_met': True, 'cell_count': 865, 'cell_area': {'DFFR_X1': 1915.2, 'XNOR2_X1': 92.568, 'MUX2_X1': 76.342, 'NAND2_X1': 75.81, 'OAI21_X1': 74.48, 'AOI21_X1': 65.968, 'NOR2_X1': 45.486, 'AND2_X1': 34.048, 'XOR2_X1': 30.324, 'OR2_X1': 20.216, 'INV_X1': 18.62, 'OAI22_X1': 6.65, 'AND3_X1': 5.32, 'NOR3_X1': 3.192, 'AOI211_X1': 2.66, 'AOI22_X1': 2.66, 'NAND3_X1': 1.064}, 'seq_area': 1915.2, 'seq_area_ratio': 0.7752, 'report_path': 'runs/full_v13a_2026-12-11/case7/eval_reports/rtl_1796975365091.log', 'error_type': None, 'error_log': None, 'runtime': 0.19}}
- 最优：{'rtl': 'runs/full_v13a_2026-12-11/case7/best.v', 'source': '37256890f9ff4fb194f37ec1a00e5917', 'evaluate': {'status': 'success', 'area': 2073.204, 'area_unit': 'um^2', 'delay': 0.5614, 'delay_unit': 'ns', 'abc_delay_ps': 561.38, 'delay_ltp': 31, 'critical_path': {'start': 'adda [17]', 'end': 'p2 [16]', 'length': 31}, 'timing_met': True, 'cell_count': 776, 'cell_area': {'DFFR_X1': 1436.4, 'XNOR2_X1': 167.58, 'XOR2_X1': 103.74, 'MUX2_X1': 98.686, 'AOI21_X1': 50.008, 'NAND2_X1': 45.486, 'NOR2_X1': 38.304, 'AND2_X1': 36.176, 'OAI21_X1': 24.472, 'OR2_X1': 18.088, 'NAND3_X1': 14.896, 'INV_X1': 11.704, 'OAI22_X1': 9.31, 'AOI211_X1': 7.98, 'AND3_X1': 3.99, 'OAI211_X1': 3.99, 'AOI22_X1': 1.33, 'NOR3_X1': 1.064}, 'seq_area': 1436.4, 'seq_area_ratio': 0.6928, 'report_path': 'runs/full_v13a_2026-12-11/case7/eval_reports/candidate_1796975384282.log', 'error_type': None, 'error_log': None, 'runtime': 0.22}, 'iteration': 2, 'hw_score': 0.125051}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 92af73543cfc4431b3586df7b58659a5 | Replace paired operand delay chains with precomputed (W+1)-bit partial-sum chains and retime carry accumulation to cut FF area while preserving cycle-exact outputs. | success | 否 | 否 | success | 2055.648 | 0.6452 | +0.0905 | accepted | 综合收益提升至 +0.0905（面积 2055.648，延时 0.6452） |
| 2 | 37256890f9ff4fb194f37ec1a00e5917 | Convert the critical p1 17-bit adder into a 2-segment carry-select (L=8, H=9) while keeping all other pipeline/register structure intact. | success | 否 | 否 | success | 2073.204 | 0.5614 | +0.1251 | accepted | 综合收益提升至 +0.1251（面积 2073.204，延时 0.5614） |
| 3 | a02a76c7c9f64c1db88a9ee5f17a3f3c | Replace per-stage operand-delay FFs with precomputed partial-sum delay chains and keep only needed carry/sum slices, removing redundant a/b delay registers. | success | 否 | 否 | success | 2073.204 | 0.5614 | +0.1251 | rejected_metric | 综合收益 +0.1251 未优于当前最优 +0.1251 |
