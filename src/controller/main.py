"""A 主控入口。

用法（项目根目录）：
    python3 -m src.controller.main --rtl <基线RTL路径> [--top <顶层模块名>]

B/C 未接入时，验证和评估会跳过并在记录里如实标注，不会伪造结果。
"""
from __future__ import annotations

import argparse
import os
import re
import sys

from .loop import Controller


def detect_top(path: str):
    """从 RTL 文件里猜顶层模块名（取第一个 module 声明）。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S)
    match = re.search(r"(?m)^\s*module\s+([A-Za-z_][A-Za-z0-9_$]*)", text)
    return match.group(1) if match else None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="A 主控：RTL 优化循环")
    p.add_argument("--rtl", required=True, help="基线 RTL 文件路径")
    p.add_argument("--top", default=None,
                   help="顶层模块名；不传则自动从 RTL 里检测")
    p.add_argument("--design-id", default="", help="设计标识，同一设计保持一致")
    p.add_argument("--case", default="",
                   help="用例名，决定 runs/<case> 目录；不传则自动推断")
    p.add_argument("--backend", default="mock", choices=["mock", "rules", "custom"],
                   help="mock 联调，rules 本地规则，custom 规则加真实模型")
    p.add_argument("--workdir", default="", help="产物目录，默认 runs/<用例名>")
    p.add_argument("--max-iters", type=int, default=5, help="最多迭代轮数")
    p.add_argument("--patience", type=int, default=3,
                   help="连续多少轮没有改进就停止")
    p.add_argument("--target-area", type=float, default=None,
                   help="达到该面积即提前停止（需要 C 已接入）")
    p.add_argument("--time-budget", type=float, default=600.0,
                   help="整次运行的秒数上限")

    # ---- 延时约束 ----
    p.add_argument("--delay-limit", type=float, default=None,
                   help="延时上限；不传表示不约束（timing_met 不参与决策）")
    p.add_argument("--delay-unit", default="ltp", choices=["ltp", "ns"],
                   help="延时单位；C 目前只产出 ltp（逻辑级数）")

    # ---- 传给 B 的验证配置 ----
    p.add_argument("--verify-mode", default="formal",
                   choices=["formal", "simulation", "both"],
                   help="B 的验证方式，默认形式验证")
    p.add_argument("--verify-timeout", type=float, default=120.0,
                   help="单次验证的超时秒数")
    p.add_argument("--induction-steps", type=int, default=None,
                   help="覆盖 B 的时序归纳深度")
    p.add_argument("--sequential", action="store_true",
                   help="时序电路验证（有寄存器/时钟时加这个）")
    p.add_argument("--clock", default=None, help="时钟信号名（时序电路必填）")
    p.add_argument("--reset", default=None, help="复位信号名")
    p.add_argument("--reset-active-low", action="store_true",
                   help="复位低电平有效")
    p.add_argument("--testbench", default=None,
                   help="仿真模式用的测试激励文件")
    p.add_argument("--observe", action="append", default=[],
                   help="仿真比对时观察的输出信号，可重复")
    p.add_argument("--extra-source", action="append", default=[],
                   help="额外 RTL 源文件，可重复")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    rtl = os.path.abspath(args.rtl)
    if not os.path.isfile(rtl):
        print(f"找不到 RTL 文件：{rtl}", file=sys.stderr)
        return 2

    if args.delay_unit == "ns" and args.delay_limit is not None:
        print("错误：C 目前只输出 ltp（逻辑级数），无法用 ns 约束判断。",
              file=sys.stderr)
        print("      请改用 --delay-unit ltp；要支持 ns 需要 C 接入 OpenSTA。",
              file=sys.stderr)
        return 2

    stem = os.path.splitext(os.path.basename(rtl))[0]
    # 公开用例的文件都叫 rtl.v，用文件名当用例名会互相覆盖；
    # 这种通用文件名就退回到父目录名（case1..case8）。
    if stem.lower() in ("rtl", "top", "design"):
        stem = os.path.basename(os.path.dirname(rtl)) or stem
    case = args.case or stem
    top = args.top or detect_top(rtl) or case
    design_id = args.design_id or top
    workdir = os.path.abspath(args.workdir or os.path.join("runs", case))

    constraints = {"delay_limit": args.delay_limit,
                   "delay_unit": args.delay_unit}

    verify_config = {
        "top": top,
        "mode": args.verify_mode,
        "sequential": args.sequential,
        "clock": args.clock,
        "reset": args.reset,
        "reset_active_low": args.reset_active_low,
        "testbench": os.path.abspath(args.testbench) if args.testbench else None,
        "observed_outputs": tuple(args.observe),
        "timeout_seconds": args.verify_timeout,
        "induction_steps": args.induction_steps,
        "extra_sources": tuple(os.path.abspath(p) for p in args.extra_source),
    }
    # 去掉没填的项，剩下的交给 B 的 from_mapping
    verify_config = {k: v for k, v in verify_config.items() if v is not None}

    ctrl = Controller(workdir=workdir, case=case, top=top, design_id=design_id,
                      backend=args.backend, max_iters=args.max_iters,
                      patience=args.patience, target_area=args.target_area,
                      time_budget_s=args.time_budget,
                      verify_config=verify_config)

    print("== 模块状态 ==")
    print(ctrl.describe_modules())
    print()
    if args.delay_limit is None:
        print("== 延时约束 == 无")
    else:
        print(f"== 延时约束 == ≤ {args.delay_limit} {args.delay_unit}")
    print(f"== 开始运行 ==  backend={args.backend}  max_iters={args.max_iters}")
    state = ctrl.run(rtl, constraints=constraints)

    print()
    print(state.report())
    print()
    print(f"产物目录：{workdir}")
    print(f"  运行记录：{os.path.join(workdir, 'run.json')}")
    print(f"  报告：    {os.path.join(workdir, 'report.md')}")
    if state.usage_total:
        print(f"  模型用量：{state.model_calls} 次调用，"
              f"{state.usage_total.get('total_tokens', 0)} token")
    if state.has_mock:
        print("\n注意：本次含 mock 数据，只能用于验证流程，不能写进实验结果。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
