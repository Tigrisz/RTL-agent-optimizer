# RTL 优化运行报告

- 用例：`case1`  顶层：`barrel_shifter`  设计标识：`barrel_shifter`
- 候选生成后端：`custom`
- 停止原因：`tiny_converged`
- 延时约束：≤ 0.2287 ns
- 模型用量：调用 3 次，输入 2733 / 输出 737 / 合计 3470 token

- 基线：{'rtl': 'benchmarks/public/opti_cases/case1/rtl.v', 'evaluate': {'status': 'success', 'area': 39.368, 'area_unit': 'um^2', 'delay': 0.1694, 'delay_unit': 'ns', 'abc_delay_ps': 169.35, 'delay_ltp': 3, 'critical_path': {'start': 'in [7]', 'end': 'ins_00.out', 'length': 3}, 'timing_met': True, 'cell_count': 28, 'cell_area': {'MUX2_X1': 27.93, 'NOR2_X1': 2.394, 'NOR3_X1': 2.128, 'NAND2_X1': 1.596, 'AND2_X1': 1.064, 'AOI21_X1': 1.064, 'INV_X1': 1.064, 'NAND3_X1': 1.064, 'OAI21_X1': 1.064}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/full_v13a_2026-12-11/case1/eval_reports/rtl_1796975286101.log', 'error_type': None, 'error_log': None, 'runtime': 0.25}}
- 最优：{'rtl': 'runs/full_v13a_2026-12-11/case1/best.v', 'source': 'f6e0c92c52094942885c0423587864f9', 'evaluate': {'status': 'success', 'area': 38.836, 'area_unit': 'um^2', 'delay': 0.1685, 'delay_unit': 'ns', 'abc_delay_ps': 168.52, 'delay_ltp': 3, 'critical_path': {'start': 'in [7]', 'end': 'out [6]', 'length': 3}, 'timing_met': True, 'cell_count': 30, 'cell_area': {'MUX2_X1': 22.344, 'AND2_X1': 3.192, 'NAND2_X1': 3.192, 'AOI21_X1': 2.128, 'NAND3_X1': 2.128, 'INV_X1': 1.596, 'NOR2_X1': 1.596, 'AOI211_X1': 1.33, 'AOI22_X1': 1.33}, 'seq_area': 0.0, 'seq_area_ratio': 0.0, 'report_path': 'runs/full_v13a_2026-12-11/case1/eval_reports/candidate_1796975288991.log', 'error_type': None, 'error_log': None, 'runtime': 0.14}, 'iteration': 2, 'hw_score': 0.008351}

| 轮次 | run_id | 策略 | 状态 | mock | 重复 | 验证 | 面积 | 延时 | 综合收益 | 决策 | 说明 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 72fd52f6433c429ca43be87621c60c0d | Collapse three mux stages into a single 8-bit variable right-shift assign, eliminating intermediate x/y nets and redundant muxes. | success | 否 | 否 | success | 38.836 | 0.1688 | +0.0078 | accepted | 综合收益提升至 +0.0078（面积 38.836，延时 0.1688） |
| 2 | f6e0c92c52094942885c0423587864f9 | Implement right shift as explicit stage-by-stage mux tree (shift by 1,2,4) to reduce mux fan-in and area vs single variable shifter. | success | 否 | 否 | success | 38.836 | 0.1685 | +0.0084 | accepted | 综合收益提升至 +0.0084（面积 38.836，延时 0.1685） |
| 3 | be446231d3ce42068a06f4f3d58ca914 | Flatten the three cascaded shift muxes into a single parallel mux tree selecting from precomputed shifted variants, reducing mux depth and area. | success | 否 | 否 | success | 38.836 | 0.1685 | +0.0084 | rejected_metric | 综合收益 +0.0084 未优于当前最优 +0.0084 |
