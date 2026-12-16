# Task B 分支说明

分支名称：`task-b-verification`

本分支维护任务 B（等价性验证模块 `src/verification/`）的独立完整实现、详细模块说明书（`docs/verification.md`）、与 A/C/D 的接口对齐文档，以及 34 项单元与真实 WSL2 工具链（Yosys 0.71+101 + Icarus Verilog 12.0）端到端测试。

> **全链路集成说明**：本分支的所有验证引擎实现已完整合入并经受全组集成测试验证（详见全链路分支 `integration/full-pipeline` 及 Round 13 完整实测归档）。本次更新已将全链路联调期间沉淀的 3 项任务 B 核心增强同步回本分支，并完善了独立说明书 `docs/verification.md`。

## 已实现与同步增强功能

- **统一调用入口**：提供 `src.verification.verify()`（第 3 参数 `config` 同时兼容 `VerificationConfig` 与普通 `dict`）、`python3 -m src.verification`（CLI 入口）和 `VerificationConfig`。
- **组合形式验证（两阶段）**：Stage 1 执行 `proc; flatten; memory; opt_clean` + `equiv_make` + `equiv_struct -icells` + `equiv_simple -undef` + `equiv_status -assert`（亚秒级证毕 `case4` `div_16bit`）；若仍有未证明单元，Stage 2 自动转入 `miter -equiv` + `sat -verify` 处理跨架构重写并输出精确 SAT 反例。
- **时序形式验证（三阶段递进）**：
  - Stage 1：`proc; flatten; memory; async2sync; opt_clean` + `equiv_struct -icells` + `equiv_simple/equiv_induct`（新增 `memory;` 下沉同步小存储阵列，全面兼容 `case6` `LIFObuffer` 类设计）；
  - Stage 2：复位保护 `miter` + `yosys-abc pdr`（IC3 可达性不变量证明，亚秒级解决 `case6`/`case8` 寄存器改写与深层 Bug，并定向 `sat -seq` 抽取可读信号表）；
  - Stage 3：宽流水线回退至 `sat -tempinduct`（步长升级至 `max(10, induction_steps + 4)`），在纯形式模式下可完整证明 `case7` 64-bit 流水线 `-90 FF` 预计算部分和重写，并严格区分 Base Case 真反例与 Induction Step 伪反例。
- **宽位宽（>32-bit）反例精准解析与 XOR 掩码**：新增 `_format_cex_value()` 与 `_wide_diff_entries()`，对 Yosys 打印 `--` 的 >32 位信号（如 65-bit `result`）自动从二进制列转为紧凑 `65'h...` 并计算前置差异掩码 `diff_<sig>=<W>'h<xor>`，同时自动锁定首个出错时钟拍，直接服务 D 模块位级定点修复。
- **日志分类严格三态隔离**：修复旧版 Yosys 0.52 `"0 are unproven"` 误判，细分 `not_equivalent`、`syntax_error`、`interface_mismatch`、`missing_top`、`unproven`、`unsupported`、`tool_error`、`timeout`，所有未证毕或工具异常保持 `equivalent=None`。
- **仿真回归与 `both` 协同**：支持 `__VCD__` / `` `VCD_PATH `` / `__SEED__` 替换、IEEE 1364 位宽扩展、别名保留、零延时 delta 毛刺折叠；`both` 模式在形式返回 `unproven` 时自动以仿真兜底捕获多周期 Bug。

## 本地运行与测试命令（WSL2 / Linux）

```bash
set -a && source tools.env && set +a
python3 -m compileall -q src/verification tests/verification
python3 -m unittest discover -s tests/verification -p "test_*.py" -v
```

当前共 **34 项测试用例全部通过**（`tests/verification/`）：

- `test_api.py`（6 项）：入参校验、`dict` 清单配置透传、缺失文件/时钟/观察信号错误处理、`is_mock` 传播；
- `test_process.py`（2 项）：子进程输出落盘与超时分类（不误判为 `not_equivalent`）；
- `test_result.py`（2 项）：结果 JSON 序列化与错误态 `equivalent=None` 不变量；
- `test_regression.py`（4 项）：VCD 零延时毛刺过滤、未知态前缀保留、别名信号、testbench 占位符替换；
- `test_yosys_engine.py`（11 项）：组合/时序脚本构造、`memory` + `async2sync` 预处理、复位极性包裹器、PDR/`tempinduct` 分类、时序首拍反例定位与 >32-bit 宽位宽二进制/XOR 差异解析；
- `test_real_tools.py`（9 项）：真实 Yosys 0.71+101 + Icarus Verilog 12.0 端到端验证，涵盖课程全部 8 个公开用例 `both` 模式验证、`case1` 改写 Bug 检测、`case6`/`case7`（含 `-90 FF` 流水线重写）/`case8` 纯形式结构重写证明与多周期深层 Bug 捕获、端口失配与语法错误检测。

## 配套文档索引

- 模块详细说明书：[docs/verification.md](verification.md)（按环境准备 → 签名参数 → 返回契约 → 执行流程 → 示例 → 注意事项完整编写）
- 组内接口对齐文档：[docs/task_b_alignment.md](task_b_alignment.md)
- 公开 8 用例验证配置清单：[configs/public_cases_manifest.json](../configs/public_cases_manifest.json)
