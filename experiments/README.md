# 精选实验与复现记录

本地批量临时输出写入 `runs/`（已在 `.gitignore` 中忽略）；精选跨轮最优 RTL、阶段总结报告与可复现测试数据整理在本目录。

## 当前归档索引

| 路径 | 内容说明 |
| :--- | :--- |
| [results_2026-12-11.md](results_2026-12-11.md) | **最新全链路实验汇总（R1–R13B）**：涵盖 Round 13A/13B 连续 8/8（16/16 全正，均值 $U_{\text{hw}} = +0.4378$）、Round 12B 单轮峰值 `+0.4887` 及 4 类 Hidden 压测（`hidden_v13b` 4/4 `+0.2128`） |
| [best_rtl_2026-12-11/](best_rtl_2026-12-11/manifest.json) | **R1–R13B 跨轮次历史最优 RTL 集合**：`case1_best.v` ~ `case8_best.v` + `manifest.json`，全部经 Yosys 形式验证通过，总面积 `-10.10%`，累计 $U_{\text{hw}} = \mathbf{+0.6139}$ |
| [round13_2026-12-11/](round13_2026-12-11/README.md) | **Round 13 完整实测数据包**：含 `public_v13a`/`public_v13b`（16 次）、`hidden_v13a`/`hidden_v13b`（8 次）每题 `best.v`、`report.md`、`run.json`，以及 4 个合成隐藏测试源码 `hidden_benchmarks/*.v` 与 `summary.json` |
| [results_2026-12-09.md](results_2026-12-09.md) / [best_rtl_2026-12-09/](best_rtl_2026-12-09/manifest.json) | 里程碑归档（R1–R8F，8/8 连续破零，跨轮最优 `+0.5640`） |
| [results_2026-12-08.md](results_2026-12-08.md) / [best_rtl_2026-12-08/](best_rtl_2026-12-08/manifest.json) | 里程碑归档（R1–R7B，跨轮最优 `+0.5006`） |
| [results_2026-12-03.md](results_2026-12-03.md) / [baseline_2026-12-02.md](baseline_2026-12-02.md) | 早期基线与联调记录 |

## 记录规范

- 保留原始用例路径、顶层、策略、验证状态、面积/延时指标与 Token/耗时统计；不保存 API 密钥、机器绝对路径或临时 `.vcd`/`.log`。
- 尚未验证的指标留空；失败、超时和无收益也如实记录。
