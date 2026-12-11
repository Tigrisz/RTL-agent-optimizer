# D 模块 V3.5

D 读取 RTL 与上轮反馈，用 Yosys 提取结构特征并选择优化提示。所有候选和修复均由 DeepSeek 生成。候选先经过 Yosys 展开、接口检查和去重，再由调用方交给 B 做等价验证、交给 C 测量面积和 OpenSTA 延时。

## 接入

安装 Yosys，或通过 `YOSYS_BIN` 指定其路径。在仓库根目录将 `.env.d.example` 复制为 `.env.d`，填写本地 DeepSeek 凭证，并用 Python 从项目根目录调用。

    from src.optimization import optimize

    candidate = optimize(
        "path/to/rtl.v",
        feedback=None,
        context={"top": "design_top"},
        backend="custom",
    )

成功时返回 `status="success"`、`candidate_path`、`source="llm"` 和模型用量。多模块文件请明确提供顶层。可通过 `feedback` 传入基线测量、B 的验证结果和 C 的评估结果。复用 `v35_engine.select`、`acceptable` 和 `rank_key` 可执行与 V3.5 相同的独立搜索策略和候选排名。

    python -m unittest discover -s tests -p test_v35.py

综合收益比较使用 50 × 面积相对下降比例 + 30 × OpenSTA 延时相对下降比例。B/C 模块与公开题测评入口可在完整的 [V3.5 分支](https://github.com/Tigrisz/RTL-agent-optimizer/tree/V3.5) 找到。
