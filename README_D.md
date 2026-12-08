# SAERO D V1.0 — RTL 优化引擎交付包

**交付性质：可部署的实验版代码，不是已完成八个官方 Case 实验的最终版。**

## 1. 目录与职责

- `src/optimization/`: D 模块实现；不改 A/B/C。
- `optimizer.py`: 保留团队接口 `optimize(current_rtl, feedback=None)`，新增 `Optimizer` 和 `optimize_batch`。
- `analyzer.py`: 词法特征 + Yosys JSON 结构、位宽、端口分析。
- `rules.json`: 24 条可检索专家知识；不等于 24 个自动重写器。
- `rule_rewriter.py`: 窄范围规则（重复 MUX 分支、条件增量器分组），复杂架构变换由 LLM 提议。
- `llm_client.py`: OpenAI-compatible DeepSeek HTTP JSON 接口，环境变量、错误分类、真实 API usage。
- `experiment.py`: 单进程多候选/Pareto 研究运行器；官方 VCD 仿真，Yosys 综合指标，逐轮记录。
- `configs/d_optimization.json`: 参数参考（当前 CLI 与内置模式为运行时配置来源）。
- `tests/`: Python 单元测试；合成微小测试片段仅用于检查软件接口，不作为 RTL 优化性能案例。
- `docs/D_optimization.md`: 技术、接口、实验约定及限制。

## 2. 安装（推荐 Ubuntu / WSL）

Python 3.9+；不依赖额外 Python pip 包。若官方 Demo 另有依赖，按照其 README 安装。

```bash
sudo apt update
sudo apt install -y git python3 yosys iverilog
mkdir -p ~/rtl-project
cd ~/rtl-project
git clone https://github.com/Tigrisz/RTL-agent-optimizer.git
git clone https://github.com/alex00153/opti_demo.git
```

若已经有仓库则直接使用，先确认工作区干净。解压交付包至独立目录，以下假设是 `~/rtl-project/D_SAERO_V1`。

**建议先在交付包目录独立跑，不必立即覆盖团队文件。**

```bash
cd ~/rtl-project/D_SAERO_V1
python3 -m unittest discover -s tests -p 'test_d_optimizer.py' -v
cp .env.d.example .env.d
chmod 600 .env.d
nano .env.d
```

填入课程实际分配的 API Key、Base URL、Model ID。不要提交 `.env.d`。模型 ID 不预设，以课程提供为准；需支持 chat/completions JSON 输出模式。

官方仓库需要检查 `equiv_agent.py`、`tools.py`、`ui_text.py`、相关配置及 `case/caseN/rtl.v` 完整存在。按其 `tools.env.example`（若存在）配置 `YOSYS_BIN`、`IVERILOG_BIN`、`VVP_BIN`。官方脚本可能优先读取自己的 tools.env；务必使其 Yosys 版本与本实验一致。使用正确的 Linux 路径（避免路径空格）。

```bash
yosys -V
iverilog -V
python3 -m src.optimization.experiment --help
```

## 3. 第一次真实实验

```bash
# 只跑 3 个候选，先验证环境
python3 -m src.optimization.experiment \
  --demo-root ../opti_demo --cases 3 --mode fast --max-candidates 3

# 全量正式研究：只读官方原始 Case
python3 -m src.optimization.experiment \
  --demo-root ../opti_demo --cases 1 2 3 4 5 6 7 8 --mode balanced

# 重点冲刺
python3 -m src.optimization.experiment \
  --demo-root ../opti_demo --cases 3 4 7 --mode max --token-budget 350000
```

默认用通用映射后 cell count 作为面积代理，用 `ltp -noff` 逻辑级数作为延时代理；默认上限是该 case 原始逻辑深度。**不是物理面积或 STA 延时，更不是课程已确认的评分口径。**

若 C 同学提供统一 Liberty 库，可加 `--liberty /absolute/path/your.lib`：采用 flatten + dfflibmap + ABC 统计映射面积，延时仍然使用单独的通用映射逻辑深度。真实课程比较需统一 C 的综合/STA 口径。

- `--rules-only`: 不调用 LLM；无匹配规则时正常停止，不保证产生候选。
- `--variant fixed`: 固定 Prompt 一次调用的对照组；不是原 Demo 的精确复刻。
- `--formal`: 在官方仿真通过后额外尝试 Yosys equiv_simple/equiv_induct；失败/超时为未判定而非不等价；该方法不是完整 reset-aware 时序证明。
- `--max-depth N`: 指定逻辑深度上限；不能传 ns。
- `--token-budget`: 根据已返回的 token usage 停止后续请求，单次输入可能导致超预算；未知用量时停止，不是硬费用上限。
- `--case-seconds`：软时间预算，在候选之间检查。单次 subprocess / HTTP 各有 timeout。
- `--allow-unverified-source`: 仅用于手动确认下载自官方的 ZIP（无 .git）；拒绝明确非官方 Git remote。默认要求 official Git origin 且 case 目录无改动。远端字符串本身不是防篡改认证；记录 commit 和 SHA256。

结果在 `runs/d_v1/<timestamp>_<id>/`，包含 manifest、summary.json/csv，以及每个 case 的原始指标、self-check、candidate 日志、候选文件、Pareto 前沿和 best.v。没有正收益时保留原始 RTL，报告 no_positive_gain。官方 VCD 仿真通过只能称测试通过，正式交付由 B 签核。

## 4. 接入团队仓库

确保目标分支没有其他人的未合并修改；从独立目录复制 **D 负责的文件**，不要整包覆盖仓库：

```bash
cd ~/rtl-project/RTL-agent-optimizer
git switch -c feature/d-saero-v1
mkdir -p src/optimization docs configs tests
cp -i ../D_SAERO_V1/src/optimization/*.py src/optimization/
cp -i ../D_SAERO_V1/src/optimization/rules.json src/optimization/
cp -i ../D_SAERO_V1/configs/d_optimization.json configs/
cp -i ../D_SAERO_V1/docs/D_optimization.md docs/
cp -i ../D_SAERO_V1/tests/test_d_optimizer.py tests/
cp -i ../D_SAERO_V1/.env.d.example .
# 编辑项目 .gitignore，加入 .env.d 和 runs/（若尚未存在）
git status --short
python3 -m unittest discover -s tests -p 'test_d_optimizer.py' -v
```

`cp -i` 会在文件已存在时要求确认。先 diff 并合并，不覆盖同学已有代码。若团队已有同名分支或接口更新，先协商。A 调用：

```python
from src.optimization import optimize
r = optimize('/absolute/path/to/parent.v', {'top':'barrel_shifter', 'run_id':'unique-case-run'})
# r['status'] == 'success' 只意味着生成了候选；随后 B.verify(golden, candidate)，C.evaluate(...)
```

## 5. 当前测试与未验证项

Python 单元测试 4 项在本交付环境通过。未执行真实 DeepSeek API、Yosys、Icarus 或官方 Case；容器没有工具，且 GitHub DNS 不可用。无实测优化收益，不预填实验数据。未提交 GitHub。D v1 独立运行器不是团队 A 实现；24 条规则中仅上述两类为确定性代码实现。多候选串行执行，暂未实现并行 worker 与跨运行经验持久化。多文件依赖/自定义参数支持需和 A/B/C 联调。
