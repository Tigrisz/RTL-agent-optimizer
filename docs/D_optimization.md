# D 技术与接口说明

## 技术架构

SAERO = Structure-Aware Evolutionary RTL Optimizer。RTL profile → 规则检索 → 窄范围规则重写 / LLM 完整重写 → 哈希去重 + Yosys 端口/参数预检查 → B/C 验证评估 → Pareto 父节点选择与下一轮反馈。面积、延时、Token 和耗时都要记录；课程评分的正式归一化方式未给出，内部只用 0.5*(1-A/A0)+0.3*(D0-D)/max(1,D0) 比较硬件收益，Token/时间作为停止预算，不冒充正式分数。

## 接口

团队接口依据：https://github.com/Tigrisz/RTL-agent-optimizer/blob/main/docs/interfaces.md 。`optimize(current_rtl, feedback=None)` 返回 JSON 字典。`status` success/failed/error/timeout；必含 candidate_path（成功时绝对路径）、strategy、error_type、error_log。可选扩展字段包括 strategy_id、source、candidate_hash、parent_hash、usage、generation_time、precheck、candidate_id、verification_status。没有真实验证时 verification_status=not_run，不提供等价判定。缺少 Yosys 时 precheck=unavailable；正式实验入口拒绝在 Yosys 不存在时运行。

建议 A 每次传递 `top`、`run_id`（每个 case/实验唯一）、`golden_rtl`、`baseline`、`delay_limit`、`history`、`last`。history 为近期字典数组，每项包含 strategy_id、equivalent、area、delay、gain、timing_met、error_type；last 包含 verify/evaluate 返回字典及 candidate_path。需要跨父节点统一去重时 run_id 必须相同。`Optimizer` 实例独立，建议每个实验新建；当前实例非线程安全，批量入口串行生成。

B 必须始终使用原始 golden，而非父节点作为比较对象。C 必须统一工具、库、配置和约束。A 只能选取真实验证通过、实际约束满足的候选作为正式最佳结果。独立实验 runner 中 best.v 只代表代理指标与官方模拟验证下的研究候选。

## 算法和重点方向

| 结构特征 | 优化策略 |
|---|---|
| 重复比较减法 | 共享差值与借位，保留严格比较和位宽 |
| 互斥算术 | 加减统一、资源共享、MUX 前移/后移 |
| 条件增量 | 分组前缀进位、专用增量器 |
| 流水线 | 部分和提前计算、操作数延迟寄存器压缩 |
| 存储与时序控制 | 指针/使能/标志简化，保持每个周期行为 |

上述方向基于通用结构而非 Case 名称；官方 case 编号仅用于 runner 找原始文件与顶层。Case3/4/7 是优先实验目标，不能硬编码候选答案。规则库是提示知识与匹配标签，只有两类实现了程序化重写，其他交由 LLM。词法分析为启发式，非完整 AST；Yosys JSON 辅助确认，端口预检查不等价于功能验证。候选使用去注释、去空白哈希近似去重，可能误合并极少数语义不同表达；只影响探索，不用于等价判定。

## 实验计划

E0 golden baseline；E1 fixed；E4 full。先按 README 运行各组同一官方 commit、同一模型、工具、约束，建议重复 3 次，比较正收益覆盖率、面积/深度收益、验证通过率、真实 token 和时间。E2/E3 独立消融尚未单独实现。正式 hidden case 应在团队通用入口测试，不允许使用 case-specific 答案或评估漏洞。

## 评估口径

官方 Demo 的 `equiv_agent.py` 采用同一 testbench 分别仿真、比较 VCD，返回 0/2/3 对应通过/失败/无法判定。runner 使用官方预置 tb（存在时）和 --no-llm，否则内置激励；具体是否 fallback 查看官方 equiv.log。真实仿真通过不是形式证明。可选 equiv_induct 对已同步状态存在条件，不能据此保证完整复位行为。若需要严格等价性，应接入 B 的经批准证明策略。

独立综合默认采用 flatten 后通用 cell count/logic depth；Liberty 可选映射面积。与官方 run_demo.sh 的综合顺序不同，避免层次化统计遗漏，但不能直接与其数值混用。需要 C 确认物理时序和正式面积口径。未确认时不宣称正式 timing_met。

## 来源与版本

- 团队接口：https://github.com/Tigrisz/RTL-agent-optimizer/blob/main/docs/interfaces.md
- 官方测试/仿真：https://github.com/alex00153/opti_demo
- 官方脚本：https://github.com/alex00153/opti_demo/blob/main/run_demo.sh
- 官方等价仿真接口：https://github.com/alex00153/opti_demo/blob/main/equiv_agent.py
- 课程大作业第 2–4 页：公开与隐藏用例、DeepSeek、Yosys 与评分要求。

本包未包含任何团队 case 或官方原始 RTL 的副本。下载并记录官方仓库 commit 后才进行实验。Python 单元测试是软件检查，不作性能证据。
