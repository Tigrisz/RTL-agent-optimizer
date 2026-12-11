# Round 13 完整实测归档（2026-12-11）

本目录保存定稿版本（Round 13）连续两轮 **公开 8 用例（16/16 全正）** 与连续两轮 **4 类合成隐藏用例（`hidden_v13a` 3/4、`hidden_v13b` 4/4）** 的精简复现数据（已剥离临时中间候选与本机绝对路径）。

## 目录结构

```text
experiments/round13_2026-12-11/
├── README.md                  # 本说明
├── summary.json               # 4 套实测汇总（机器可读）
├── hidden_benchmarks/         # 4 个合成隐藏测试电路源码（用于直接复现）
│   ├── hidden_fir_mac.v
│   ├── hidden_fsm_ctrl.v
│   ├── hidden_prio_arbiter.v
│   └── hidden_seq_alu_pipe.v
├── public_v13a/case1..case8/  # Round 13A 每题 best.v + report.md + run.json
├── public_v13b/case1..case8/  # Round 13B 每题 best.v + report.md + run.json
├── hidden_v13a/<name>/        # Hidden 13A 每题 best.v + report.md + run.json
└── hidden_v13b/<name>/        # Hidden 13B 每题 best.v + report.md + run.json
```

## 核心指标总览

| 套件 | 正收益数 | 总面积变化 | 累计 $U_{\text{hw}}$ | 总 Token | 总耗时 | 调用 / 重复 |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: |
| **public_v13a** | **8 / 8** | `4610.578 → 4139.758 µm²` (`-10.21%`) | **`+0.4217`** | `99,061` | `99.5 s` | `32 / 2` |
| **public_v13b** | **8 / 8** | `4610.578 → 4119.542 µm²` (`-10.65%`) | **`+0.4539`** | `95,825` | `91.9 s` | `28 / 1` |
| **hidden_v13a** | **3 / 4** | `2011.490 → 1835.394 µm²` (`-8.75%`) | **`+0.2042`** | `45,299` | `42.6 s` | `15 / 0` |
| **hidden_v13b** | **4 / 4** | `2011.490 → 1829.810 µm²` (`-9.03%`) | **`+0.2128`** | `45,303` | `137.5 s` | `16 / 0` |

## 复现命令（WSL2）

```bash
set -a && source tools.env && set +a
# 1. 全量单元测试（67/67）
bash run_tests.sh

# 2. 复现公开用例（示例：case7）
python3 -m src.controller.main \
  --rtl benchmarks/public/opti_cases/case7/rtl.v \
  --case case7 --backend custom --workdir runs/repro_case7 --max-iters 5 --patience 4

# 3. 复现合成隐藏用例（示例：hidden_seq_alu_pipe）
python3 -m src.controller.main \
  --rtl experiments/round13_2026-12-11/hidden_benchmarks/hidden_seq_alu_pipe.v \
  --case hidden_seq_alu_pipe --backend custom --workdir runs/repro_hidden_pipe --max-iters 5 --patience 4
```
