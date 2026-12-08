# 全链路联调前准备与组内统一清单

整理日期：2026-11-28  
适用阶段：B / C / D 模块合入 `main` 前及首次全链路（`A → D → B → C → A`）联调启动前  
说明：助教的 `opti_demo` 仅作为基础参考基线；本组目标是在验证准确性（Yosys 0.71 形式验证 + Icarus 仿真）、评估精准度（Yosys 0.71 + OpenSTA 3.2.0 真实物理延时）与优化策略上全面超越基础 Demo。

---

## 一、全链路联调前必须先解决的 4 项代码 / PR 事项

### 1. 成员 C（PR #3：`src/evaluation/`）合并前同步与细节确认
> 好消息：C 已在本地升级到 **Yosys 0.71 + OpenSTA 3.2.0** 评估链路，去除了 `pyosys` 依赖，加上了 `-sv` 和 `-flatten`，并已能导出 `mapped.v` 与真实纳秒级物理延时（如 `case7` 基线面积 `2470.608 µm²`、最小周期 `0.68 ns` / `1470.85 MHz`、寄存器占比 `77.52%` 及关键路径 JSON）。

合并前请 C 同步确认以下 5 点：
- [ ] **推送新版 OpenSTA 评估代码到 PR #3**：目前 GitHub 上 PR #3 仍是旧版 `ltp` 实现，请将最新的 Yosys 0.71 + OpenSTA 3.2.0 版本推上 `feature/evaluation-c`，并在 `tools.env.example` 补充 OpenSTA 可执行路径字段（如 `STA_BIN` / `OPENSTA_BIN`）。
- [ ] **第三方依赖 `python-dotenv`**：C 的 `evaluator.py` 引入了 `from dotenv import load_dotenv`（已在 `requirements.txt` 补充 `python-dotenv>=1.0.0`）。合入 `main` 后全组必须重新执行 `pip install -r requirements.txt`（或由 C 改为标准库解析 `tools.env`，实现全仓零额外依赖）。
- [ ] **顶层 `import` 强制检查 `tools.env`**：旧版 `evaluator.py` 在模块导入时就会检查 `tools.env` 里的 `YOSYS_BIN` / `LIB_FILE` 并直接 `raise RuntimeError`，会导致 A 探测模块或跑单测直接崩溃。请确认新版已把路径检查移到 `evaluate()` 函数内部（缺失时返回 `status="error"`）；同时联调前全组成员都需在仓库根目录配好本地 `tools.env`。
- [ ] **临时报告目录不污染仓库**：确保每轮评估产物目录（`synthesis.ys`、`mapped.v`、`yosys.log`、`opensta_*.rpt/json`）接收 A 传入的 `report_dir` 或统一写入被 `.gitignore` 忽略的 `runs/` 目录，不写进 `experiments/reports/`。
- [ ] **返回字段与健壮性收尾**：返回字典明确标明 `area_unit: "um^2"`、`delay_unit: "ns"`（`ltp` 如保留可单列字段，不与物理延时混淆）；若 `area` 或 `delay` 解析失败返回 `status="error"`；顶层模块名优先采用 A 显式传入的 `top`（不依赖未过滤注释的正则猜测）；清理旧版第 102 行多余的 `00`。

### 2. 解开成员 A 与成员 C 的 `delay_limit` / `timing_met` 死锁
- [ ] A 的决策规则要求 `timing_met == True` 才接受候选并更新 `best.v`；但当前 A 默认传给 C 的 `delay_limit` 为 `None`，C 收到 `None` 时返回 `timing_met = None`——若不打通，**所有候选都会被 A 当作 `rejected_timing` 拒收，永远不会产出 `best.v`**。
- [ ] **修复方案**：A 在评估完原始基线 RTL 后，若外部未指定目标延时上限，自动以基线真实物理延时（`baseline["delay"]`，单位 `ns`）或本组设定的更优约束目标写入 `delay_limit`，保证每轮 C 都能给出明确的 `timing_met = True / False`。

### 3. 成员 A（主控 `src/controller/`）合入与调用参数补齐
- [ ] **推送主控代码**：将 `src/controller/` 分支推送到 GitHub 并发起 PR，供全组合入联调。
- [ ] **调用 B 时透传可选第 3 参数 `config`**：B 的 `verify(golden_rtl, candidate_rtl, config=None)` 已原生支持直接传入普通 `dict`（含 `top`、`sequential`、`clock`、`reset`、`reset_active_low`、`testbench`、`observed_outputs`、`mode`、`run_dir`、`timeout_seconds`）。A 接入时请传入 `config`，确保 `case5`–`case8` 与隐藏时序用例正确走时序验证并把产物归档到每轮目录下。
- [ ] **细分 B 的错误反馈给 D**：遇到 B 返回 `syntax_error` / `interface_mismatch` / `missing_top`（属于 D 生成代码本身的语法或端口破坏），应将精简后的 `error_log` 通过 `feedback["verify"]` 反馈给 D 修复，不要当成外部 EDA 工具故障直接跳过。
- [ ] **（加分优化）向 D 透传 C 的关键路径/面积构成摘要**：C 新版已产出 `opensta_path.json` 和寄存器面积占比（例如 `case7` 寄存器占总面积 `77.52%`），A 后续可将其中的精简瓶颈摘要放进 `feedback["evaluate"]`，大幅提升 D 的定向优化效果。

### 4. 成员 B（PR #4）与公共用例仓库准备
- [ ] **清理 PR #4 标题**：将误拼接的标题改为 `B：等价性验证模块（Yosys 形式验证 + Icarus 仿真回归）及 8 用例清单`。
- [ ] **合并四个模块分支到 `main`**：按序 review 并合入 PR #2（D）、PR #3（C，含 OpenSTA 更新）、PR #4（B）与 A 的主控 PR。
- [ ] **统一导入 8 个公开用例**：将课程 8 个公开用例（`case1`–`case8` 及 `case1_tb.v`–`case8_tb.v`）统一导入 `benchmarks/public/`，并把 `configs/public_cases_manifest.json` 中的路径对齐到 `benchmarks/public/`。

---

## 二、全组联调前必须统一冻结的 5 项标准

| 编号 | 统一项 | 需拍板的具体内容 |
| --- | --- | --- |
| 1 | **工具链与本地环境** | 全组统一 **Yosys 0.71**、**OpenSTA 3.2.0**（请 C 同步本机安装方式/路径给全组）、**Icarus Verilog 12.0** 及**同一份 `NangateOpenCellLibrary_typical.lib`**（核对校验一致）；全员安装最新 `requirements.txt`（含 `python-dotenv`），并在仓库根目录配好本地 `tools.env`（含 `YOSYS_BIN`、`STA_BIN`、`IVERILOG_BIN`、`VVP_BIN`、`LIB_FILE`）与 `.env`。 |
| 2 | **评估指标与接收标准** | 冻结面积口径（`µm²`，`-flatten` 映射后总面积）、真实物理延时口径（OpenSTA `ns`，组合为 input-to-output、时序为 `period_min` / reg-to-reg，基线与候选完全一致）以及最优候选接收策略（满足延时上限前提下缩小面积，兼顾 $0.5 S_{\text{area}} + 0.3 S_{\text{delay}} + 0.1 S_{\text{token}} + 0.1 S_{\text{runtime}}$）。 |
| 3 | **公共接口与状态协议** | A / B / C / D 统一使用 `top` 作为顶层字段名，统一以 `configs/public_cases_manifest.json` 驱动 8 个公开用例；严格遵守 `status`（`success` / `failed` / `error` / `timeout`）、`equivalent`（工具异常/超时必须 `null`）和 `is_mock` 协议。 |
| 4 | **每轮产物与归档目录** | 所有中间运行日志、候选 RTL、`mapped.v`、验证与 OpenSTA 报告统一落在 gitignored 的 `runs/<case_id>/iter_<NNN>/` 下，禁止写入 `experiments/`；只有最终精选结果才手动归档至 `experiments/`。 |
| 5 | **公开与隐藏用例策略** | 统一每轮工具超时、最大迭代轮数、`patience` 与收敛判断；针对 4 个**未知时序隐藏用例（Hidden Case，评测时可能无预置 testbench）**，提前冻结 A + B 在无 testbench 场景下的参数识别（`top`、`clock`、`reset`）与 `mode="formal"` 兜底方案，确保既不误判等价也不卡死。 |

---

## 三、推荐联调启动顺序（三步走）

1. **合入 `main` 并完成全员环境对表**
   - 拉取合并后的 `main` → 执行 `pip install -r requirements.txt` → 确认 WSL2 已装好 **Yosys 0.71 + OpenSTA 3.2.0 + Icarus Verilog 12.0** → 配置本地根目录 `tools.env` / `.env` → 各自运行模块自测（B 运行 `python3 -m unittest discover -s tests/verification -p "test_*.py" -v` 确认 30/30 全绿）。
2. **先跑 `mock` 闭环通车验证**
   - 选取 1 个组合用例（`case1` `barrel_shifter`）和 1 个时序用例（`case5` `verified_accu` 或 `case7` `verified_adder_64bit`），运行 `A + D(mock) + B(真实 Yosys/iverilog) + C(真实 Yosys/OpenSTA)`，检查目录落盘、`delay_limit` 传递、状态分流与报告输出完全无报错。
3. **切换真实大模型跑通 8 个公开用例并持续打磨**
   - 正式开启多轮真实优化迭代，结合 B 的精简反例和 C 的 OpenSTA 关键路径/面积分布反馈持续打磨优化效果，并重点排查真实 LLM 候选在复杂用例（如 `case4` `div_16bit`、`case7` 64 位流水线、`case8` 多周期除法器）上的验证与评估边界。
