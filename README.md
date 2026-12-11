# A 模块（主控 / 调度 / 记录）独立包

本目录只包含 A 负责的代码和文档，从 `RTL-agent-optimizer` 仓库中抽取。

## 目录

```
A_module/
├── src/controller/
│   ├── __init__.py
│   ├── main.py        命令行入口
│   ├── loop.py        主循环、决策、定点修复
│   ├── modules.py     探测并加载 B/C/D
│   └── state.py       运行状态与落盘
├── tests/
│   └── test_controller_flow.py
├── docs/
│   ├── A_controller_工作流程.md      第一版接口设计（126f37b）
│   └── A_controller_实现说明.md/.docx 当前实现（c9e0c14）
└── README.md
```

## 依赖

A 本身只依赖 Python 标准库，但**完整运行需要 B/C/D 三个模块**：

| 模块 | 路径（在完整仓库中） |
|---|---|
| B 等价验证 | `src/verification/` |
| C 综合评估 | `src/evaluation/` |
| D 候选生成 | `src/optimization/` |

所以这个包不能脱离 `RTL-agent-optimizer` 仓库独立跑。

## 放回完整仓库

```bash
cp -r src/controller/*   <仓库>/src/controller/
cp tests/test_controller_flow.py <仓库>/tests/
cp docs/A_controller_*   <仓库>/docs/
```

## 在当前仓库中的运行方式

```bash
cd ~/projects/RTL-agent-optimizer

# 冒烟（不调模型）
python3 -m src.controller.main \
  --rtl benchmarks/public/opti_cases/case1/rtl.v --backend mock

# 真实优化
python3 -m src.controller.main \
  --rtl benchmarks/public/opti_cases/case4/rtl.v \
  --top div_16bit --backend custom --delay-limit 100 \
  --max-iters 4 --patience 4 --case case4_run
```

## 自测

```bash
python3 -m unittest tests.test_controller_flow -v
```

## 接口速查

```python
# D
optimize(current_rtl, feedback, context, history_path, backend)

# B
verify(golden_rtl, candidate_rtl, verify_config)

# C
evaluate(rtl_path, constraints)   # {"delay_limit": ..., "delay_unit": "ltp"}
```
