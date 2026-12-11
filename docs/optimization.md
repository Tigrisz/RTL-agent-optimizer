# D：独立候选生成与反馈处理模块

从仓库根目录运行，使用 Python 3.10+ 标准库，无新增依赖：

```bash
python -m src.optimization tmp/opti_demo/case/bench/popcount3/popcount3_v1_behavioral.v --backend mock
python -m unittest discover -s tests -p test_optimization.py -v
```

命令向 stdout 输出 JSON；success 退出码为 0，其他结果为 1。候选保存至
`runs/optimization/<uuid>/candidate.v`（SystemVerilog 使用 .sv），返回绝对路径。
每次调用创建新目录，不覆盖输入。mock 明确返回 `is_mock: true`，只复制输入源码以检查流程。

真实调用：复制根目录 `.env.example` 为 `.env`，填写 `LLM_BACKEND=custom`、
`LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` 和 `LLM_TIMEOUT_SECONDS`。
base 必须为 HTTPS API 前缀，例如服务需要 `/v1` 时应包含该路径；程序追加 `/chat/completions`。
采用非流式 JSON 请求，读取 `choices[0].message.content`，其他协议需要额外适配。
进程环境变量逐项覆盖本地文件；支持简单 KEY=VALUE 和成对引号，不展开变量或执行 shell。
不自动从真实后端回退 mock，不重试；一次调用最多发起一个模型请求，不跟随重定向。
`LLM_MAX_TOKENS` 控制单次输出上限（64..8192，默认 2048）；触及上限返回 output_truncated，不保存截断候选。
DeepSeek 使用 `LLM_THINKING=disabled`，保持模型为 deepseek-v4-pro；其他服务不支持此参数时将该项删除。

```bash
python -m src.optimization path/to/current.v --env-file .env --backend custom --feedback path/to/feedback.json
```

密钥只保存在环境变量或被 Git 忽略的本地 `.env` 中。程序不打印配置、密钥、原始响应或异常正文。
此入口只生成候选，不运行 Yosys、仿真或性能评估。

Python 接入：

```python
from src.optimization import optimize

result = optimize(current_rtl, feedback)  # 兼容原有两个位置参数，feedback 可为 None
# 可选：output_dir、env_file、backend、context、history_path
```

反馈示例（这些数值/状态仅用于说明格式，不是实验结论）：

```json
{
  "verify": {"status": "failed", "equivalent": false, "error_log": "位宽相关反例摘要"},
  "evaluate": null,
  "baseline": null,
  "tried_strategies": ["area_simplify"],
  "candidate_id": "iter_001"
}
```

验证反例触发功能修复，语法或接口错误触发局部修复。模块在源码中定位互斥加减或延迟操作数加进位的结构，按目标信号选择面积或时序策略。未匹配时沿用通用策略。

可同时传入 `feedback.baseline` 和 `feedback.evaluate`。当前 C 的无单位 `delay` 按逻辑深度（级）处理。使用同一配置的基线和候选；可在两者写入相同的 `config_id` 标识配置。可选的静态时序结果放在 `evaluate.sta`，例如 `{"status":"success","unit":"ns","path_delay":2.3,"slack":-0.3,"startpoint":"r1/Q","endpoint":"r2/D"}`。示例数值仅用于说明字段。D 把指标、变化量及识别的目标信号写入提示词和 `record.json` 的 `guidance` 字段。
策略均为待检验假设，不保证收益，不根据案例名称硬编码。
工具执行错误不会被当作不等价。反馈上限 64000 字符，进入 prompt 的长日志截断至 1500 字符，列表只保留最后 6 项。
完整 RTL 不截断；单文件源码超过 64000 字符时返回 input_error。

模板沿用 `tmp/opti_demo/prompts/rtl_optimize.md` 的面积优先、保持接口和单代码块要求，
在正式模块中扩展反馈与周期语义约束，不依赖 tmp 文件。不按案例名选择或硬编码提示词。
模型可返回一个 verilog/systemverilog 代码块，也可返回单个 JSON 代码块，使用 `old` 和 `new` 精确替换在输入中只出现一次的片段。两种输出均重建完整候选并检查 module/endmodule 成对；这不是语法解析、
完整性证明或功能验证。context 可记录参数与约束，但不会执行 elaboration、展开 include 或自动收集多文件依赖，不应直接用于复杂工程闭环。

2026-10-14 检查：7 项 unittest 通过，包含 HTTP 适配器模拟、反馈策略、错误分类、
候选隔离及原始源码保护；popcount3 示例通过显式 mock 完成保存。
当时本地真实调用返回 config_error。该历史状态已由下方 2026-10-17 真实生成记录更新。
候选未经过 B/C 验证评估，没有功能正确或性能提升结论。课程 8 个源码仍待提供。

## 2026-10-17：DeepSeek 接入检查

- 本地 `.env` 配置官方地址 `https://api.deepseek.com` 和模型 `deepseek-v4-pro`；密钥只保存在被 Git 忽略的本地配置。
- 固定短文本连通性检查成功，服务返回模型 `deepseek-v4-pro` 和 `OK`，共消耗 10 token。
- 本次连通性检查不发送 RTL 或项目文件；结果保存在本地 `runs/optimization/api_smoke_check.json`。
- 最初发送 Demo RTL 的测试被自动审批拒绝；用户随后明确授权，已完成下方真实生成测试。文本连通性与 RTL 生成分别记录。
- 后续仅更换密钥时，更新 `.env` 中的 `LLM_API_KEY`，保持模型与地址不变；如设置了同名进程环境变量，应同步更新，因为环境变量优先。

## 设计上下文、历史与调用记录

```python
result = optimize(
    current_rtl, feedback,
    context={"design_id": "example", "top": "TopModule", "parameters": {},
             "constraints": {"delay_limit": None, "delay_unit": None}},
    history_path="runs/example/history.jsonl",
)
```

- context 上限 8000 字符，原样传给模型；顶层、参数、周期及延时约束由调用者提供，未知值填 null。
- history_path 是单个串行会话的 JSONL；同 design_id、同 context、同真实/mock 后端才共享历史。design_id 未指定时使用输入绝对路径。
- 同一设计的后续输入路径变化时，应保持 design_id 与约束一致；不同设计或参数配置不要共用 design_id/context。
- 每轮保存 prompt.md、candidate.v/.sv 和 record.json；错误在输出目录可创建时也会留存记录。
- 返回额外字段包括 run_id、record_path、prompt_path、model、usage、elapsed_seconds、feedback_is_mock、candidate_hash、candidate_fingerprint、is_duplicate、duplicate_of。
- source/candidate_hash 用于文本追溯；fingerprint 忽略注释和排版并保留 token 边界，用于识别原样返回或重复代码，不是语义等价证明。
- is_duplicate=true 仍可返回 success，表示生成与保存完成；A 可跳过重复评估或切换策略。D 不自动追加付费请求。
- 近期最多 6 条生成摘要进入 prompt；历史文件本身持续保存。历史文件不提供并发锁，调用者应串行使用或每个设计分开文件。
- 本模块不管理全局最优版本或收敛停止，正式循环交给 A。

CLI 对应增加 `--context context.json --history runs/example/history.jsonl`。

## 独立演示与真实结果

```bash
# 仅复制输入、模拟反馈、无 API 消耗
python -m src.optimization.demo --backend mock

# 最多 3 次真实 API 请求，含一次明确标注的模拟时序反馈
python -m src.optimization.demo --backend custom
```

演示使用 tmp/opti_demo 下的 popcount3、addsubz，支持 `--demo-root` 指定其他 Demo 根目录。
它是 D 的开发演示入口，不是完整优化主控；每次从原始 RTL 生成，不将未经验证的候选提升为新的可信基线。

2026-10-17 已完成 3 次真实生成，共 1703 token：popcount3 首轮仅删除注释；addsubz 首轮原样返回；
addsubz 在模拟时序反馈后切换 timing_restructure 并生成另一写法。前两项由改进后的 token 指纹复核为无实质变化。
本次重跑共 17 项 unittest 通过，包含注释级重复检测、跨设计历史隔离、截断拒收、元数据与模拟反馈标记。
精选输入、候选、实际 prompt、token 和事后去重审计见 [实验快照](../experiments/demo_2026-10-17/README.md)。
这些结果只证明真实生成链路与反馈分支可工作，没有等价、面积或延时改善结论。

## D V3.0 本机实验

在 Windows PowerShell 中运行以下命令。第一条复用 V2 balanced 的每例 8 次尝试和 40000 token 软预算，第二条仅测一个用例。

```powershell
& D:\RTL_optimizer\project\scripts\run_v3.ps1 -Attempts 8 -Budget 40000
& D:\RTL_optimizer\project\scripts\run_v3.ps1 -Cases 7 -Attempts 1
```

默认每例 12 次、60000 token。启动器使用 Ubuntu-SRTP、项目 tools.env 与私有 .env.d，只读取固定提交的 opti-upstream。模型调用可能产生费用。每次请求返回后统计用量，最后一次请求可能超出软预算。

独立搜索由 D 选择父候选，B 和 C 负责验证及测量。通过 D_ENGINE=v3 也可从 A 的 run_opti_demo 入口使用同一生成器，此时由 A 决定接受、回退和停止。未设置该变量时 A 仍使用 V2。

V3 依据网表位宽、寄存器链、逻辑路径和映射报告选择策略。对于流水加法结构，它会尝试多种分段求和树，再由 B 筛选。相同单元分布、面积和深度只作为搜索去重提示。低面积但深度超标的候选可以继续迭代。最终要求 B 通过、面积严格下降且 LTP 不超过原设计。LTP 单位为逻辑级数。时序电路的 bounded-formal 仅覆盖配置的有界范围。

在 D:\RTL_optimizer\runs 中查看本次目录的 summary.json 和各例 candidates.jsonl。对应 -check 目录中的 verified_summary.json 只采用重新验证和测量通过的结果，未改善的用例按原始面积计算。recheck.json 含每个选中候选的哈希、验证等级和综合证据。

## D V3.1

在项目目录打开 PowerShell。默认调用 DeepSeek，使用同一官方提交和 Nangate45 工具链。每个用例优先采用历史复验中面积最小的候选，重新经过 B 和 C，计入本轮尝试。省略 -Inherit 可独立搜索。启动器只接受 runs 下的复验目录名。

```powershell
.\scripts\run_v3.ps1 -Version v31 -Attempts 8 -Budget 40000
.\scripts\run_v3.ps1 -Version v31 -Attempts 8 -Budget 40000 -Inherit v3-20261208-094629-661-check,d-v2-recheck
.\scripts\run_v3.ps1 -Version v31 -Attempts 8 -Budget 40000 -Inherit v31-20261208-185823-224-check
```

使用 A 主控时可设置 D_ENGINE=v31。独立搜索器支持复验结果继承和根据反例选择修复父候选。复验汇总的 strategy 和 inherited_from 字段标记每个设计的来源。B 验证和 C 评估都显式指定设计顶层，避免测到文件开头的辅助模块。

分段比较变换按严格无符号比较拆开高、低位，保留相等时的原始选择。流水加法树只在有效位到达时提交输出，允许无效内部数据无需复位。可在加载 tools.env 的 WSL 环境额外执行以下差分仿真，输出目录须为新目录。

```bash
python3 -m scripts.stress_pipeline ../runs/v31-20261208-185823-224-check/case7/attempt_1/candidate.v ../runs/stress-repeat
```

V3.1 的串行进位方案先并行求局部和，随后每级合并一段。它与平衡树方案竞争，前者优先降低面积，后者可保留更多逻辑深度余量。局部和的分段边界随总位宽及有效位流水级数计算。比较链规则通过匹配声明形式识别零扩展比较式，其他写法可能无法命中。实验仅覆盖指定上游提交及默认参数。

本机运行入口为 D:\RTL_optimizer\运行-V3.1.ps1。默认继承 V2 和 V3.0 已复验的结果。加 -Fresh 从原始 RTL 开始。V3.1 最终继承实验目录为 v31-20261208-185823-224，独立实验目录为 v31-20261208-185857-914。两轮每例最多 8 次尝试，40000 token 软预算。开发期试验与规则筛选开销没有计入单轮预算。

## D V3.2

V3.2 沿用 V3 系列的专用策略。前八次尝试优先从官方原始 RTL 枚举候选，随后可根据综合结果继续迭代。专用变换涵盖右移器、舍入增量、符号幅值运算、组合除法器、四输入累加器、LIFO、流水加法器和迭代除法器。每个候选都经过相同的 B、C 检查。若需要继承，传入 -Inherit 并指定已有复验目录。

在 Windows PowerShell 从项目目录启动独立搜索。

```powershell
.\scripts\run_v3.ps1 -Version v32 -Attempts 8 -Budget 40000
```

本地快捷入口为 D:\RTL_optimizer\运行-V3.2.ps1。团队 A 主控可通过 D_ENGINE=v32 使用同一候选生成器。比较口径为原始设计的综合面积和 LTP 上限，顺序逻辑的等价检查使用课程配置下的有界验证和仿真。

## D V4.0

V4 搜索使用通用指令和当前 RTL 的综合网表。模型会看到寄存器组、直接传输关系、输出依赖链、扇出和综合反馈，并根据验证结果切换到修复、降深度或继续缩面积。候选通过团队 B 后由 C 测量，按原始面积和 LTP 比较。A 主控通过 D_ENGINE=v4 使用同一候选生成器。

```powershell
.\scripts\run_v3.ps1 -Version v4 -Attempts 8 -Budget 40000
.\scripts\run_v3.ps1 -Version v4-direct -Attempts 8 -Budget 40000
.\scripts\run_v3.ps1 -Version v4 -RenameRtl -Cases 2,3,5,7 -Attempts 8 -Budget 40000
```

V4-direct 每轮从同一起点直接让模型生成候选。它与 V4 使用相同的模型、尝试次数、软预算和 B/C 工具。RenameRtl 会改写已知内部标识符并先运行 B，所有候选仍与同一官方 RTL 比较。改名实验衡量标识符敏感性。公开设计的拓扑和功能仍然相同。报告注明原始起点或改名起点，汇总工具分开处理两种输入。

## STA 延时报告

正式实验同时输出面积、Yosys LTP 逻辑深度和 OpenSTA 延时。安装 OpenSTA 并确保 sta 可在 PATH 上找到，或在 tools.env 中设置 OPENSTA_BIN。OpenSTA 读取 C 评估面积时产生的同一份门级网表及 Liberty。默认采用理想单时钟和零外部 I/O 延时，分析输入到输出、输入到寄存器、寄存器到寄存器、寄存器到输出，取可用路径类型的最大值。寄存器终点包含建立时间。默认未加载布线寄生参数。

summary.json 和 verified_summary.json 的 baseline_real_delay_ns 为原始 RTL 的延时。候选字段分别为 strict_best_real_delay_ns 和 real_delay_ns，real_delay_gain_pct 为候选相对于基线的下降比例。每次 STA 的分路径统计及日志路径保存在 C 输出和 recheck.json。验证未通过的候选不会进入 C；缺少时序结果会标明状态，LTP 不会被填入纳秒字段。多时钟设计需要设计专用时序约束。

## D V3.3

V3.3 用面积和 OpenSTA 延时的加权改善率选优。每例相对原始电路分别计算面积和纳秒延时变化，乘以 50 和 30 后相加。保留现有等价性和 LTP 上限检查。独立测评会记录所有尝试的 token 和运行耗时，达到一定改进后可提前结束。这个计算用于本地策略对照，课程实际得分由正式排名决定。

```powershell
.\scripts\run_v3.ps1 -Version v33 -Attempts 8 -Budget 40000
```

A 主控可设置 D_ENGINE=v33，按同一面积和 OpenSTA 延时指标选优。显式使用 --delay-unit ns 后，延时上限也以 OpenSTA 纳秒值判断。项目本地 .env.d 的密钥优先于同名环境变量，模板只填写占位符。

## D V3.4

V3.4 在 `opti_demo` 上搜索分组译码、并行进位、流水线切片和除法借位等结构。默认测评把 Yosys 逻辑级数作为诊断值，用等价性、Nangate45 面积和 OpenSTA 延时选优。主控仍会执行显式设置的时序上限。搜索优先比较低成本候选，收益偏小时再用已测候选及面积、纳秒延时反馈请求模型改写。

```powershell
.\scripts\run_v3.ps1 -Version v34 -Attempts 8 -Budget 40000
```

独立复验用同一版上游 RTL 和测试平台。`verified_summary.json` 记录逐题面积、逻辑级数、纳秒延时、验证结果及搜索开销。主控可设置 `D_ENGINE=v34`。

## D V3.5

规则根据 RTL 和 Yosys 网表识别电路结构，选择优化提示。候选及修复均由 DeepSeek 生成。搜索从上游 RTL 开始，并根据等价性反例或面积、OpenSTA 延时反馈迭代。只有通过 B 验证、C 测量且综合收益为正的候选会入选。题目无合格候选时交付原始 RTL，保留实际 token 与时间记录。

```powershell
.\scripts\run_v3.ps1 -Version v35 -Attempts 7 -Budget 32000
.\scripts\run_v3.ps1 -Version v35 -Attempts 3 -Budget 28000 -Model deepseek-v4-pro -ReasoningEffort low -MaxOutputTokens 9000 -RequestTimeoutSeconds 150
```

A 主控可设置 `D_ENGINE=v35` 并使用 `custom` 后端。本地 DeepSeek 凭证从 `.env.d` 加载。`verified_summary.json` 按题记录候选来源、面积、布局布线前 OpenSTA 延时、搜索 token 和耗时。多轮实验可汇总各轮的模型候选及累计开销。
