# A：Controller 工作流程说明

> 读者：B / C / D、组长
> 目的：说清楚 A 在调什么、期待你们返回什么、一轮是怎么走的。
> 代码位置：`src/controller/`（`main.py` / `loop.py` / `modules.py` / `state.py`）

---

## 1. 职责边界

A 只做四件事：

1. **调度**：按顺序调用 D、B、C
2. **记录**：每轮落盘，可复现
3. **决策**：这一版要不要留下
4. **停止**：什么时候结束、输出什么

A **不写**验证、综合、优化策略，也不改你们的内部实现。

---

## 2. 调用关系

```
                ┌──────────────────────────────┐
                │           A（controller）      │
                │  runs/<case>/history.jsonl    │
                └──┬───────────┬───────────┬────┘
                   │ optimize  │ verify    │ evaluate
                   ▼           ▼           ▼
                 ┌─────┐    ┌─────┐    ┌─────┐
                 │  D  │    │  B  │    │  C  │
                 └──┬──┘    └──┬──┘    └──┬──┘
                    │          │          │
              候选文件路径   等价/错误   面积/延时
                    └──────────┴──────────┘
                               ▼
                    A 决策 → 记录 → 是否更新 best
```

**B/C/D 之间不直接调用**，所有数据经 A 转手。

---

## 3. 一次运行的完整时序

```
启动
 ├─ 探测 D/B/C 是否可导入，打印状态
 ├─ 创建 runs/<case>/ 目录
 ├─ 评估基线（C 可用时）
 └─ 进入循环（最多 max_iters 轮）
      │
      ├─ 调 D.optimize(...)
      │   ├─ status != success ──────────→ 记 error，计一次"无改进"
      │   ├─ is_duplicate = true ────────→ 记 duplicate，跳过 B/C
      │   └─ 拿到 candidate_path
      │
      ├─ 调 B.verify(golden, candidate)（B 可用时）
      │   ├─ status = error/timeout ─────→ 记 verify_error（不算不等价）
      │   ├─ equivalent = false ─────────→ 记 rejected_verify，反馈给 D
      │   └─ equivalent = true ──────────→ 继续
      │
      ├─ 调 C.evaluate(candidate, constraints)（C 可用时）
      │   ├─ timing_met = false ─────────→ 记 rejected_timing
      │   ├─ area >= 当前最优 ───────────→ 记 rejected_metric
      │   └─ area < 当前最优 ────────────→ 记 accepted，复制 best.v
      │
      ├─ 记录本轮，组装 feedback 给下一轮
      └─ 判断是否停止
 └─ 保存 run.json / records.jsonl / report.md
```

---

## 4. A 调用你们的参数

### 4.1 调用 D（候选生成）

```python
optimize(current_rtl, feedback, context, history_path, backend) -> dict
```

| 参数 | 说明 |
|---|---|
| `current_rtl` | **绝对路径**。第一轮是基线，之后是当前最优 |
| `feedback` | 第一轮 `None`；之后是按第 5 节组装的字典 |
| `context` | `{design_id, top, parameters, constraints}`，见下 |
| `history_path` | `runs/<case>/history.jsonl`，同一设计保持不变 |
| `backend` | `"mock"` 或 `"custom"`，由命令行 `--backend` 传入 |

`context` 的具体内容：

```python
{
    "design_id": "opt_top",        # 同一设计保持一致
    "top": "opt_top",              # 顶层模块名
    "parameters": {},              # 参数覆盖，一般为空
    "constraints": {               # 延时约束，未知填 None
        "delay_limit": None,
        "delay_unit": None,
    },
}
```

A 实际使用 D 返回的这些字段：

| 字段 | 用途 |
|---|---|
| `status` | 决定是否继续 |
| `candidate_path` | 交给 B/C |
| `strategy` | 记入记录和 `tried_strategies` |
| `is_duplicate` / `duplicate_of` | 重复则跳过 B/C |
| `is_mock` | 标记本轮数据来源 |
| `run_id` | 作为 `candidate_id` 回传 |
| `error_type` / `error_log` | 记入记录并反馈 |
| `usage` / `elapsed_seconds` | 记入记录（报告统计待补） |

### 4.2 调用 B（等价验证）

```python
verify(golden_rtl, candidate_rtl) -> dict
```

两个参数都是**文件路径**。A 期望返回：

| 字段 | 取值 | A 的处理 |
|---|---|---|
| `status` | `success` / `failed` / `error` / `timeout` | 区分"不等价"和"工具故障" |
| `equivalent` | `true` / `false` / `null` | 只有 `true` 才继续 |
| `error_type` | 如 `not_equivalent`、`sim_fail` | 记入记录 |
| `error_log` | 简短摘要（建议 ≤4KB） | 作为反馈给 D |
| `log_path` | 完整日志路径（可选） | 记入记录 |

**注意**：工具报错或超时时 `equivalent` 必须是 `null`，不能填 `false`——否则会被当成"功能不等价"，误导 D。

### 4.3 调用 C（综合评估）

```python
evaluate(rtl, constraints) -> dict
```

`constraints` 与传给 D 的 `context["constraints"]` 相同。A 期望返回：

| 字段 | 取值 | A 的处理 |
|---|---|---|
| `status` | `success` / `error` / `timeout` | 失败则本轮作废 |
| `area` | 数字，µm² | 与当前最优比较 |
| `delay` | 数字 | 记入记录 |
| `timing_met` | `true` / `false` / `null` | 只有 `true` 才可能接受 |
| `report_path` | 报告路径（可选） | 记入记录 |

**注意**：`timing_met` 在延时口径未确认前必须为 `null`，不能默认 `true`。

---

## 5. 每轮传给 D 的 feedback 结构

```python
{
    "is_mock": False,                 # 这份反馈是否为模拟数据
    "candidate_id": "iter_001",       # 上一轮 run_id
    "verify": { ... },                # B 的完整返回，没有则 None
    "evaluate": { ... },              # C 的完整返回，没有则 None
    "baseline": { ... },              # 基线的评估结果
    "tried_strategies": ["share_multiplier", ...],  # 已尝试策略
}
```

A 的判定：候选本身是 mock，或验证/评估结果为 `None`，`is_mock` 就置 `true`。

---

## 6. 决策规则（按顺序判断，命中即停）

| 顺序 | 条件 | 决策 | 说明 |
|---|---|---|---|
| 1 | `status != success` | `error` | 生成失败 |
| 2 | `is_duplicate` | `duplicate` | 跳过 B/C |
| 3 | B 未接入 | `unverified` | 不参与最优评选 |
| 4 | B 返回 `error` / `timeout` | `verify_error` | **不算不等价** |
| 5 | `equivalent = false` | `rejected_verify` | 错误日志反馈给 D |
| 6 | C 未接入 | `verified_no_eval` | 无法判断面积/延时 |
| 7 | C 返回非 `success` | `eval_error` | 本轮作废 |
| 8 | `timing_met != true` | `rejected_timing` | 延时超限 |
| 9 | `area >= 当前最优` | `rejected_metric` | 没有变小 |
| 10 | 以上都通过 | `accepted` | 更新最优 |

---

## 7. 最优版本规则

只有同时满足以下三条，才复制为 `runs/<case>/best.v`：

1. B 判定 `equivalent = true`
2. C 判定 `timing_met = true`
3. 面积严格小于当前最优

失败、超时、未验证的候选**一律不更新** `best.v`。

---

## 8. 停止条件（满足任一即停）

| 条件 | 参数 | 默认 |
|---|---|---|
| 达到最大轮数 | `--max-iters` | 3 |
| 连续无改进 | `--patience` | 2 |
| 达到目标面积 | `--target-area` | 不启用 |
| 超出时间预算 | `--time-budget` | 600 秒 |

> "无改进"包括：生成失败、重复、验证失败、延时超限、面积未下降、未验证。

---

## 9. 产物目录

```
runs/<case>/
├── history.jsonl      D 写的历史记录
├── iter_001/
│   └── candidate.v    D 写的候选
├── best.v             A 写的历史最优
├── run.json           A 写的完整记录
├── records.jsonl      A 写的一行一轮
└── report.md          A 写的人读报告
```

`run.json` 每轮记录包含：轮次、`run_id`、候选路径、策略、状态、`is_mock`、`is_duplicate`、验证状态、面积、延时、是否达标、决策、原因、耗时、token 用量。

---

## 10. mock 处理

| 标记 | 含义 |
|---|---|
| `is_mock` | 本轮候选是否为模拟生成 |
| `feedback_is_mock` | 本轮收到的反馈是否为人工模拟 |

规则：

- 任何一轮出现 `is_mock = true`，`run.json` 的 `has_mock` 置 `true`
- 报告顶部会打印"本次运行含 mock 数据，不能作为真实验证/评估结果"
- mock 数据**不得**写入 `experiments/`，也不得进入期末报告

---

## 11. 当前接入状态

| 模块 | 状态 | 影响 |
|---|---|---|
| D | 未接入 | 使用占位实现：复制输入，`is_mock = true` |
| B | 未接入 | 所有轮次记为 `unverified`，不产生最优版本 |
| C | 未接入 | 无法判断面积/延时 |

启动时会打印：

```
D 候选生成：未接入，使用占位实现（...）
B 等价验证：未接入，本轮跳过验证（...）
C 综合评估：未接入，本轮跳过评估（...）
```

---

## 12. 如何运行与自测

```bash
# 运行
python3 -m src.controller.main \
    --rtl <基线RTL路径> \
    --top <顶层模块名> \
    --backend mock

# 自测（不依赖 B/C/D）
python3 -m unittest tests.test_controller_flow -v
```

常用参数：`--max-iters`、`--patience`、`--target-area`、`--time-budget`、`--workdir`、`--design-id`。

---

## 13. 需要各位配合的事

### 给 D

- [ ] 把 `optimize` 推到 `src/optimization/`
- [ ] 确认五个参数名与第 4.1 节一致
- [ ] 返回字段至少包含第 4.1 节表格里的那些
- [ ] `candidate_path` 返回**绝对路径**
- [ ] 重复判定请忽略注释和排版（A 不做二次判重）

### 给 B

- [ ] `verify(golden_rtl, candidate_rtl)` 两个参数都是路径
- [ ] 工具故障/超时时 `equivalent = null`，`status = error/timeout`
- [ ] `error_log` 控制在 4KB 以内，只留可读摘要
- [ ] 组合/时序各提供一个可复现的最小样例

### 给 C

- [ ] `evaluate(rtl, constraints)` 的 `constraints` 字段与 D 的 `context.constraints` 一致
- [ ] 明确 `delay` 的口径与单位（ltp 级数 或 ns）
- [ ] 延时口径未确认时 `timing_met = null`
- [ ] 面积单位统一为 µm²

---

## 14. 已知限制

1. 单次调用没有超时控制，只有整次运行的时间预算
2. `usage` 只记录未汇总，报告里还没有 token 统计
3. 退出码固定为 0，暂不支持 CI 判断成败
4. 不支持断点续跑
5. 时序用例的复位序列尚未特殊处理
