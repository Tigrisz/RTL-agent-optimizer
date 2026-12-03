# opt_top：资源复用案例（老师 demo 复现）

## 来源

老师 `opti_demo` 仓库在提交 `f6380d5` 里删掉了这个用例，代码从历史提交 `9c956c8` 恢复：

```bash
git show 9c956c8:case/rtl/opt_top.v
git show 9c956c8:case/rtl/stim_opt_top.v
```

原设计有两条 8×8 乘法路径，用 `sel` 二选一。每个周期只用一个乘积，所以两个乘法器可以合并成一个。

## 复现结果

运行命令：

```bash
python3 -m src.controller.main \
  --rtl experiments/opt_top_demo/rtl.v \
  --top opt_top --backend custom --delay-limit 30 --max-iters 3
```

| 指标 | 老师 README | 本机实测 |
|---|---|---|
| 基线面积 | 764.218 | 758.366 |
| 优化后面积 | 403.256 | 422.940 |
| 面积收益 | −47.2% | **−44.2%** |
| 基线延时（ltp） | 19 | 25 |
| 优化后延时（ltp） | 18 | 24 |
| 等价性 | PASS | PASS（Yosys 形式验证） |
| 决策 | 接受 | 第 1 轮 `accepted` |

第 1 轮就被接受，之后两轮为重复候选。

## 生成的代码

```verilog
wire [W-1:0] m1 = sel ? c : a;
wire [W-1:0] m2 = sel ? d : b;
assign y = m1 * m2;
```

与老师参考版（`mul_a` / `mul_b`）是**同一个变换**，仅变量名不同。

## 为什么数字不完全一样

| 项 | 本机 | 老师 README |
|---|---|---|
| Yosys | 0.52 | 未知（可能更新） |
| 标准单元库 | NangateOpenCellLibrary_typical.lib | 同系列，版本可能不同 |
| 综合流程 | `synth -flatten` → `ltp -noff` → `dfflibmap` → `abc` → `stat -liberty` | 可能不同 |

基线面积只差 0.8%，但延时差 6 级，说明两边 `ltp` 口径或综合脚本不一致。**跨环境只能比相对收益，不能比绝对数字。**

## 这个案例的用途

证明「流程本身能拿到大收益」：只要电路里存在可复用的运算块，同一套 Agent 在 opt_top 上能降 44%，在 case4 上能降 20%。其余用例收益为 0，是电路本身没有冗余空间，不是流程失效。
