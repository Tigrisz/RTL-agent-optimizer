# A 模块实现说明（主控 / 调度 / 记录）

> 对应仓库版本：`c9e0c14`（2026-12-11）
> 旧的《A_controller_工作流程.md》写于 `126f37b`（第一版），与当前实现有差异，见第 10 节。

---

## 1. 概述

A 是唯一调用 B/C/D 的模块，本身**不实现验证、综合或优化算法**。它负责四件事：

1. **调度**：按顺序调用 D → B → C
2. **记录**：每轮落盘，可复现
3. **决策**：这一版要不要留下
4. **停止**：什么时候结束、输出什么

---

## 2. 文件清单与职责

| 文件 | 职责 | 关键内容 |
|---|---|---|
| `src/controller/main.py` | 命令行入口 | 参数解析、顶层自动识别、组装 `constraints` 与 `verify_config`、创建 `Controller` |
| `src/controller/loop.py` | 主循环 | `Controller` 类：`run()`、`_decide()`、`_feedback()`、`_accumulate_usage()`、`_accepts_config()` |
| `src/controller/modules.py` | 模块探测 | `load_optimizer/load_verifier/load_evaluator()`，动态导入 B/C/D；D 缺失时用 `fallback_optimize` |
| `src/controller/state.py` | 运行状态 | `RunState`：基线、最优、每轮记录、token 总账、`save()` 写 `run.json`/`records.jsonl`/`report.md` |
| `src/controller/__init__.py` | 包声明 | 仅一行 docstring，没有导出 |

---

## 3. 文件之间的依赖关系

```
main.py
  │  解析参数
  ▼
loop.py  Controller
  ├── modules.py   load_optimizer() / load_verifier() / load_evaluator()
  │        │
  │        ├── src.optimization.optimize      (D)
  │        ├── src.verification.verify        (B)
  │        └── src.evaluation.evaluate        (C)
  │
  └── state.py     RunState
           │
           └── 写 runs/<case>/{run.json, records.jsonl, report.md, best.v}
```

- `main.py` 只依赖 `loop.py`
- `loop.py` 依赖 `modules.py` 和 `state.py`
- `modules.py` 与 `state.py` 互不依赖
- B/C/D 之间**不直接调用**，所有数据经 A 转手

---

## 4. 启动流程

命令：

```bash
python3 -m src.controller.main --rtl <文件> --top <顶层> --backend custom ...
```

`main.py` 的步骤：

1. 校验 `--rtl` 文件存在
2. `--top` 未传时，用正则从 RTL 里识别第一个 `module`
3. 用例名：文件名；若文件名是 `rtl/top/design`，退回父目录名（避免 8 个用例都写进 `runs/rtl`）
4. 组装两份配置：

```python
constraints = {"delay_limit": args.delay_limit, "delay_unit": args.delay_unit}

verify_config = {
    "top": top, "mode": args.verify_mode, "sequential": args.sequential,
    "clock": args.clock, "reset": args.reset,
    "reset_active_low": args.reset_active_low,
    "testbench": ..., "observed_outputs": tuple(args.observe),
    "timeout_seconds": args.verify_timeout,
    "extra_sources": ...,
}
```

5. 创建 `Controller(...)`，调用 `ctrl.run(rtl, constraints=constraints)`
6. 打印模块状态、约束、报告、产物路径

---

## 5. Controller 初始化：怎么找到 B/C/D

`modules.py` 用 `importlib.import_module` + `getattr` 探测：

| 模块 | 导入目标 | 缺失时的行为 |
|---|---|---|
| D | `src.optimization.optimize` | 使用 `fallback_optimize`（复制输入，`is_mock=True`） |
| B | `src.verification.verify` | `None`，每轮决策记 `unverified` |
| C | `src.evaluation.evaluate` | `None`，每轮决策记 `verified_no_eval` |

同时用 `inspect.signature` 判断 B 是否接受第三个 `config` 参数：

```python
self._verifier_takes_config = _accepts_config(self.verifier)
```

启动时打印：

```
D 候选生成：已接入 src.optimization.optimize
B 等价验证：已接入 src.verification.verify
C 综合评估：已接入 src.evaluation.evaluate
B 调用方式：三段式 verify(golden, candidate, config)
```

---

## 6. 一次迭代的调用顺序

```
① C.evaluate(基线)                      只测，不改
      ↓ 记录 baseline / best.v 副本
② D.optimize(...)                       生成候选
      ↓ candidate_path
③ 判重（D 返回 is_duplicate）
      ↓
④ B.verify(基线, 候选, verify_config)   等价验证
      ↓ 只有 equivalent=true 才继续
⑤ C.evaluate(候选, constraints)         综合评估
      ↓
⑥ A._decide(...)                        接受 / 拒绝
```

### 6.1 调用 D

```python
res = self.optimizer(
    current_rtl=current_rtl,       # 路径：基线或上一版最优
    feedback=feedback,             # 上一轮结果，首轮 None
    context=context,               # design_id / top / parameters / constraints
    history_path=history_path,     # runs/<case>/history.jsonl
    backend=self.backend,          # mock / custom
)
```

A 实际使用 D 的字段：`status`、`candidate_path`、`strategy`、`is_mock`、`is_duplicate`、`duplicate_of`、`run_id`、`usage`、`error_type`、`error_log`。

### 6.2 调用 B

```python
if self._verifier_takes_config:
    ver = self.verifier(baseline_path, res["candidate_path"], verify_cfg)
else:
    ver = self.verifier(baseline_path, res["candidate_path"])
```

两个参数都是**文件路径**。A 使用：`status`、`equivalent`、`error_type`、`error_log`、`verification_method`、`proof_level`。

关键规则：工具故障/超时时 `equivalent` 必须是 `null`，不能是 `false`。

### 6.3 调用 C

```python
ev = self.evaluator(baseline_path, constraints)          # 基线
ev = self.evaluator(res["candidate_path"], constraints)  # 候选
```

`constraints = {"delay_limit": ..., "delay_unit": "ltp"}`。A 使用：`status`、`area`、`delay`、`timing_met`、`error_log`。

**只有 B 判定等价才会调用 C**（先验证后评估）。

---

## 7. 决策规则

`_decide()` 按顺序判断，命中即停：

| 顺序 | 条件 | 决策 |
|---|---|---|
| 1 | D 生成失败（`status != success` 或无路径） | `error` |
| 2 | `is_duplicate` | `duplicate`（跳过 B/C） |
| 3 | B 未接入 | `unverified` |
| 4 | B 返回 `error` / `timeout` | `verify_error`（不算不等价） |
| 5 | `equivalent != true` | `rejected_verify` |
| 6 | C 未接入 | `verified_no_eval` |
| 7 | C 非 `success` | `eval_error` |
| 8 | 有延时约束但 `timing_met != true` | `rejected_timing` |
| 9 | 面积 ≥ 当前最优 | `rejected_metric` |
| 10 | 以上都通过 | `accepted` |

只有 `accepted` 会：

- 复制候选到 `runs/<case>/best.v`
- 更新 `state.best`
- 把 `current_rtl` 指向该候选
- 清零 `no_improve`

---

## 8. 定点修复（`rejected_verify` 专用）

B 判不等价时，A 不会立刻回到基线，而是：

```python
current_rtl = res["candidate_path"]     # 下一轮输入换成被拒候选
repair = True                            # 反馈里带 repair=true
consecutive_verify_fail += 1
```

同时把当前最优版本的全文放进 `feedback["reference_rtl"]`，让模型对照修改。

限制：**连续两次都修不好就放弃**，回到 `best.v` 换策略。

语法错误（`verify_error`）不进入修复流程，直接回 `best.v`。

反馈结构：

```python
{
  "is_mock": res["is_mock"],        # 只表示候选是否模拟生成
  "missing_stages": ["evaluate"],   # 哪几步没跑
  "candidate_id": run_id,
  "verify": {...},                  # B 的完整返回（含反例）
  "evaluate": {...},                # C 的完整返回
  "baseline": {...},                # 基线评估
  "tried_strategies": [...],
  "repair": true,                   # 仅修复轮
  "reference_rtl": "...",           # 仅修复轮
}
```

---

## 9. 停止条件与产物

| 条件 | 参数 | 默认 |
|---|---|---|
| 达到最大轮数 | `--max-iters` | 5 |
| 连续无改进 | `--patience` | 3 |
| 达到目标面积 | `--target-area` | 不启用 |
| 超出时间预算 | `--time-budget` | 600 秒 |

“无改进”包括：生成失败、重复、验证失败、延时超限、面积未下降、未验证、修复失败。

产物：

```
runs/<case>/
├── best.v            历史最优（初始化时复制基线）
├── run.json          完整记录（含 constraints、usage_total、model_calls）
├── records.jsonl     一行一轮
└── report.md         人读报告
```

每轮记录字段：轮次、`run_id`、候选路径、策略、状态、`is_mock`、`is_duplicate`、验证状态、等价性、验证方式、证明强度、错误详情、面积、延时、`timing_met`、决策、原因、耗时、token。

---

## 10. 与旧文档（`126f37b`）的差异

旧文档 `docs/A_controller_工作流程.md` 是 A 的第一版设计稿，以下内容已过时：

| 项 | 旧文档 | 当前实现 |
|---|---|---|
| B 调用 | `verify(golden, candidate)` 两参数 | **三段式**，带 `verify_cfg` |
| 延时约束 | 无 | `--delay-limit` + `timing_met` 判断 |
| CLI 参数 | 基础几个 | 增加 `--delay-limit/--unit/--sequential/--clock/--reset/--testbench/--observe/--case` |
| 修复 | 无 | 被拒候选回流 + 参考版本，最多 2 轮 |
| token | 只记不算 | `usage_total` / `model_calls` 汇总 |
| 错误详情 | 只记摘要 | `verify_error_type/log`、`eval_error_log` |
| 默认轮数 | 3 轮 / patience 2 | 5 轮 / patience 3 |
| 第 11 节接入状态 | 写着 B/C/D 未接入 | 已全部接入 |

版本对应：

```
126f37b  A 第一版（旧文档）
c9e0c14  当前实现（本文档）
```

---

## 11. 常用命令

```bash
# 快速冒烟（不调模型）
python3 -m src.controller.main --rtl benchmarks/public/opti_cases/case1/rtl.v --backend mock

# 组合电路
python3 -m src.controller.main \
  --rtl benchmarks/public/opti_cases/case4/rtl.v \
  --top div_16bit --backend custom --delay-limit 100 \
  --max-iters 4 --patience 4 --case case4_run

# 时序电路
python3 -m src.controller.main \
  --rtl benchmarks/public/opti_cases/case5/rtl.v \
  --top verified_accu --backend custom --delay-limit 15 \
  --max-iters 4 --patience 4 --case case5_run \
  --sequential --clock clk --reset rst_n --reset-active-low \
  --verify-mode both \
  --testbench benchmarks/public/opti_cases/tb/case5_tb.v \
  --observe valid_out --observe data_out
```
