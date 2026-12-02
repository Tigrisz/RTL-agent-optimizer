"""A 主控入口。

用法（项目根目录）：
    python3 -m src.controller.main --rtl <基线RTL路径> --top <顶层模块名>

B/C 未接入时，验证和评估会跳过并在记录里如实标注，不会伪造结果。
"""
from __future__ import annotations

import argparse
import os
import sys

from .loop import Controller


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="A 主控：RTL 优化循环")
    p.add_argument("--rtl", required=True, help="基线 RTL 文件路径")
    p.add_argument("--top", default="", help="顶层模块名（D 的 context 需要）")
    p.add_argument("--design-id", default="", help="设计标识，同一设计保持一致")
    p.add_argument("--backend", default="mock", choices=["mock", "custom"],
                   help="传给 D 的后端：mock 不调模型，custom 真调")
    p.add_argument("--workdir", default="", help="产物目录，默认 runs/<用例名>")
    p.add_argument("--max-iters", type=int, default=3, help="最多迭代轮数")
    p.add_argument("--patience", type=int, default=2,
                   help="连续多少轮没有改进就停止")
    p.add_argument("--target-area", type=float, default=None,
                   help="达到该面积即提前停止（需要 C 已接入）")
    p.add_argument("--time-budget", type=float, default=600.0,
                   help="整次运行的秒数上限")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    rtl = os.path.abspath(args.rtl)
    if not os.path.isfile(rtl):
        print(f"找不到 RTL 文件：{rtl}", file=sys.stderr)
        return 2

    case = os.path.splitext(os.path.basename(rtl))[0]
    top = args.top or case
    design_id = args.design_id or top
    workdir = os.path.abspath(args.workdir or os.path.join("runs", case))

    ctrl = Controller(workdir=workdir, case=case, top=top, design_id=design_id,
                      backend=args.backend, max_iters=args.max_iters,
                      patience=args.patience, target_area=args.target_area,
                      time_budget_s=args.time_budget)

    print("== 模块状态 ==")
    print(ctrl.describe_modules())
    print()
    print(f"== 开始运行 ==  backend={args.backend}  max_iters={args.max_iters}")
    state = ctrl.run(rtl)

    print()
    print(state.report())
    print()
    print(f"产物目录：{workdir}")
    print(f"  运行记录：{os.path.join(workdir, 'run.json')}")
    print(f"  报告：    {os.path.join(workdir, 'report.md')}")
    if state.has_mock:
        print("\n注意：本次含 mock 数据，只能用于验证流程，不能写进实验结果。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
