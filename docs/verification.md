# Task B：Verification 等价性验证模块说明书

`src/verification` 负责作为 RTL 自动优化闭环的硬性正确性门禁，验证候选 RTL 与黄金基线 RTL 在组合逻辑或逐周期时序语义上严格等价，并在不等价时提取精简高信息量反例供主控 A 与优化模块 D 定点修复。它绝不修改 golden RTL，每次运行在独立目录保存脚本、完整工具日志、运行元数据与结构化 JSON 结果。核心入口为 `src/verification/api.py` 中的 `verify()` 函数。

---

## 1. 环境准备

- **形式验证工具**：`Yosys`（推荐 0.52+ / 0.71+，内置 `yosys-abc` 支持 PDR/IC3 无界可达性证明）。
- **仿真回归工具**（`mode="simulation"` 或 `"both"` 时需要）：`Icarus Verilog`（`iverilog` + `vvp`）。
- **工具路径配置**：可在项目根目录 `tools.env` 或进程环境变量中指定：

```bash
YOSYS_BIN=/path/to/yosys
IVERILOG_BIN=/path/to/iverilog
VVP_BIN=/path/to/vvp
```

路径解析优先级为：**`VerificationConfig` 显式字段 > 进程环境变量 > `tools.env` > 系统 `PATH`**。模块仅依赖 Python 3 标准库；工具缺失或入参非法时不会抛未捕获异常，而是安全返回结构化错误字典并落盘 `run_metadata.json` 与 `verify_result.json`。

---

## 2. 函数签名与参数

### Python API

```python
from src.verification import VerificationConfig, verify

result = verify(
    golden_rtl: str | Path,
    candidate_rtl: str | Path,
    config: VerificationConfig | Mapping[str, Any] | None = None,
) -> dict
```

### 命令行入口（CLI）

```bash
python3 -m src.verification <golden.v> <candidate.v> \
  --top <TopModule> --mode formal [--sequential --clock clk --reset rst_n --reset-active-low] \
  --run-dir runs/verify_demo
```

`config` 同时兼容 `VerificationConfig` 实例与普通 `dict`（自动适配 `top_module` / `recommended_induction_steps` 等清单别名并忽略多余元数据字段），核心字段如下：

| 字段 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `mode` | `"formal"` | `"formal"`（纯形式）/ `"simulation"`（纯仿真）/ `"both"`（先形式后仿真） |
| `top` | `None` | 顶层模块名；为 `None` 时剥离注释后自动从 `golden_rtl` 提取首个 `module` |
| `sequential` | `False` | `True` 开启时序等价验证（此时必须显式提供 `clock`） |
| `clock` / `reset` / `reset_active_low` | `None` / `None` / `False` | 时钟名、复位名与复位有效电平（用于 `ABC PDR` 复位保护包裹器及 `tempinduct`/BMC 复位假设） |
| `induction_steps` | `4` | 时序归纳基础步长（Stage 3 `tempinduct` 自动放大至 `max(10, induction_steps + 4)`） |
| `timeout_seconds` | `120.0` | 单次验证总超时预算（秒） |
| `testbench` / `observed_outputs` / `seed` | `None` / `()` / `1` | 仿真模式激励文件、比对输出端口列表与随机种子（替换 `__SEED__`） |
| `extra_sources` / `include_dirs` / `defines` | `()` | 多文件 RTL 依赖、头文件路径与宏定义 |
| `run_dir` | `runs/verification/<ts>-<id>` | 独立运行产物目录 |
| `is_mock` | `False` | 真实工具为 `False`；可控假工具单测为 `True` |

---

## 3. 返回值与字段语义

```python
{
    "status": "success",                   # "success" / "failed" / "error" / "timeout"
    "equivalent": True,                    # True（等价）/ False（确定不等价）/ None（未证毕或异常）
    "error_type": None,                    # 见下方分类说明
    "error_log": None,                     # 面向 A/D 反馈的精简反例或诊断摘要（<= 800 字符）
    "log_path": "runs/verification/.../yosys.log",
    "verification_method": "yosys-formal", # "yosys-formal" / "iverilog-regression" / "yosys-formal+iverilog-regression"
    "proof_level": "bounded-formal",       # "formal" / "bounded-formal" / "bounded-simulation" / "formal+bounded-simulation" / None
    "is_mock": False,
    "elapsed_seconds": 0.4123,
}
```

### 字段与状态分类约束

- **三态 `equivalent` 严格隔离**：
  - `status="success", equivalent=True`：仅当后端明确证明等价（0 个 unproven `$equiv` 单元 / SAT 无反例 / PDR 证毕）或仿真波形完全一致时返回；
  - `status="failed", equivalent=False, error_type="not_equivalent"`：仅当形式引擎或仿真明确捕获具体反例时返回；
  - `status="error" / "timeout", equivalent=None`：所有归纳未收敛（`unproven`）、语法/综合错（`syntax_error`）、端口失配（`interface_mismatch`）、缺顶层（`missing_top`）、不支持特性（`unsupported`）、工具异常（`tool_error`）或超时（`timeout`）一律保持 `equivalent=None`，绝不将工具异常或 `unproven` 误判为通过或不等价。

---

## 4. 实现方法（按执行顺序）

### 4.1 参数归一化、前置校验与元数据落盘（`api.py`、`config.py`）
- `VerificationConfig.from_mapping()` 兼容 `dict` 传参并校验 `mode`、`timeout_seconds > 0`、文件存在性、时序电路必含 `clock`、仿真模式必含 `testbench` 与 `observed_outputs`。
- 提前在 `run_dir/run_metadata.json` 落盘完整运行配置与探测到的真实工具版本号（`tool_versions`），即使入参校验失败也保持一致落盘契约。

### 4.2 双设计独立 Stash 与预处理（`yosys_engine.py: _stash_design_lines`）
- 将 `golden` 与 `candidate` 分别执行：
  - 组合：`read_verilog -formal -sv ...` → `hierarchy -check -top <top>` → `proc; flatten; memory; opt_clean` → `design -stash gold/gate` → `design -reset`；
  - 时序：在 `memory;` 后增加 `async2sync;` 将 `$adff` 异步复位寄存器规范化为同步等价电路，同时通过 `memory;` 将小型同步存储阵列（如 `case6` `LIFObuffer`）下沉为触发器与多路器。
- 双 stash 隔离使两个文件可以直接使用相同顶层模块名，不改动任何源代码。

### 4.3 组合电路两阶段形式证明（`sequential=False`）
1. **Stage 1（结构化等价快速证明）**：执行 `equiv_make gold gate equiv` → `equiv_struct -icells` → `equiv_simple -undef` → `equiv_status -assert`，亚秒级证明 `case4`（`div_16bit`）等含共享子锥的大型组合电路。
2. **Stage 2（Miter + SAT 兜底）**：若 Stage 1 仍有未证明 `$equiv` 单元（如跨架构深度重写或真实不等价 Bug），在剩余超时预算内自动执行 `miter -equiv -flatten -make_outputs gold gate miter` + `sat -verify -prove trigger 0 -show-inputs -show-outputs -set-def-inputs miter`，完成形式等价证明（`proof_level="formal"`）或输出具体 SAT 反例表。

### 4.4 时序电路三阶段递进形式证明（`sequential=True`）
1. **Stage 1（结构归纳）**：`equiv_make` → `equiv_struct -icells` → `equiv_simple -undef -seq <N>` → `equiv_induct -undef -seq <N>` → `equiv_status -assert`（通过时标记 `proof_level="bounded-formal"`）。
2. **Stage 2（复位保护 Miter + `yosys-abc pdr` / IC3）**：当 Stage 1 因内部寄存器改名/删减（如 `case6` 去 pop 清零、`case8` 压缩保存寄存器）或不可达状态返回 `unproven` 时，自动探测端口并生成带 `started` 复位保护的 miter，导出 AIGER 交由 `yosys-abc pdr`（IC3 可达性不变量发现）在亚秒级完成无界证明或定位精确出错帧号；若发现反例（`was asserted in frame K`），自动在目标帧号运行定向 `sat -seq` 抽取可读信号表。
3. **Stage 3（Miter + `sat -tempinduct` 时间归纳）**：若宽位宽深流水线（如 `case7` 64-bit 四级流水线）导致 PDR 超时，在剩余超时预算内自动回退至 `sat -tempinduct -tempinduct-def -maxsteps <max(10, induction_steps + 4)>`（附带复位极性假设）。严格区分 Base Case 失败（真反例 → `not_equivalent`）与 Induction Step 失败（伪反例 → 保守返回 `error / unproven`）。

### 4.5 面向 D 反馈的高信号反例提取（`summarize_yosys_error`）
- **首拍精准定位**：针对时序 SAT 表格按 `step` 分组，优先挑选**最早出现 `trigger != 0` 或 `gold_* != gate_*` 的时钟拍**，剔除后续级联污染。
- **宽位宽（>32-bit）二进制自动转十六进制 + XOR 差异掩码**：当 Yosys 对 >32 位信号（如 65-bit `result`）在 Dec/Hex 列打印 `--` 时，`_format_cex_value()` 自动把二进制列转为紧凑 `65'h...`，同时 `_wide_diff_entries()` 计算并前置输出精确异或差异掩码 `diff_<sig>=<W>'h<xor>`，大幅提高 LLM 定点修复准确率并压缩 Token。

### 4.6 仿真回归与 `both` 模式协同（`regression.py`、`api.py`）
- 使用 `iverilog`/`vvp` 分别仿真 golden 与 candidate，自动替换 `__VCD__` / `` `VCD_PATH `` / `__SEED__`；按 IEEE 1364 位宽左扩展规则解析 VCD，保留共享 symbol 别名信号、区分 `x`/`z` 未知态、折叠同时间戳零延时 delta 毛刺，精确报告首个分歧时刻与信号值。
- `mode="both"` 先跑形式再跑仿真：两者均通过返回 `formal+bounded-simulation` / `bounded-formal+bounded-simulation`；当形式验证为 `unproven` 时仍会继续执行仿真回归——若仿真抓到多周期波形分歧直接返回确定性 `failed / not_equivalent`，若仿真通过仍保守保持 `unproven`。

---

## 5. 使用示例

### （1）组合电路形式验证
```python
from src.verification import verify

res = verify(
    "benchmarks/public/opti_cases/case4/rtl.v",
    "runs/cand_case4.v",
    {"mode": "formal", "timeout_seconds": 120},
)
print(res["status"], res["equivalent"], res["error_log"])
```

### （2）时序电路形式验证（兼容 `dict` 配置）
```python
from src.verification import verify

res = verify(
    "benchmarks/public/opti_cases/case7/rtl.v",
    "runs/cand_case7.v",
    {
        "top": "verified_adder_64bit",
        "mode": "formal",
        "sequential": True,
        "clock": "clk",
        "reset": "rst_n",
        "reset_active_low": True,
        "induction_steps": 4,
    },
)
```

### （3）命令行执行 `both` 模式并运行本模块全部 34 项单测
```bash
# CLI 验证示例
python3 -m src.verification golden.v candidate.v --top TopModule --mode both \
  --testbench stim_tb.v --observe out --run-dir runs/verify_demo

# 运行任务 B 全部 34 项单元与真实工具集成测试
python3 -m compileall -q src/verification tests/verification
python3 -m unittest discover -s tests/verification -p "test_*.py" -v
```

---

## 6. 注意事项

1. **时序验证必须显式指定 `clock`**：未提供 `clock` 且 `sequential=True` 时会直接返回 `invalid_input`（在全链路中由主控 A 的 `detect_rtl_interface()` 自动识别传入）。
2. **`unproven` 是保守拒收，不是误判**：当候选对大型乘法器或深层状态机做了超出当前归纳深度的结构重排时，验证器如实返回 `status="error", equivalent=None, error_type="unproven"`，保护优化闭环绝不放行未证毕候选。
3. **跨平台路径与日志隔离**：Yosys 脚本内部所有文件路径均统一做双引号与正斜杠转义（`_quote_yosys`），日志通过 `-l` 落盘，测试临时文件统一使用系统临时目录，不在仓库根目录留存垃圾文件。
4. **测试覆盖**：`tests/verification/` 共 **34 项测试**（`test_api.py`、`test_process.py`、`test_real_tools.py`、`test_regression.py`、`test_result.py`、`test_yosys_engine.py`），完整覆盖 8 个公开用例真实工具端到端验证、`case6`/`case7`（含 `-90 FF` 预计算流水线重写）/`case8` 纯形式重写证明与多拍 Bug 捕获、宽位宽反例解析与异步复位处理。
