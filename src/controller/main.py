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

_RESET_NAME_RE = re.compile(
    r"^(?:i_|in_|sys_|n_?|a|s)?(?:rst|reset)(?:_?(?:n|b|ni|i|low|high|in))?$",
    re.I,
)


def _select_top_module(text: str) -> tuple[str | None, str]:
    """从包含单个或多个 module 的 RTL 文本中选出顶层模块名及其模块体。"""
    modules: list[tuple[str, str]] = []
    for m in re.finditer(r"(?m)^\s*module\s+([A-Za-z_][A-Za-z0-9_$]*)", text):
        name = m.group(1)
        end_m = re.search(r"\bendmodule\b", text[m.start():])
        body = text[m.start():m.start() + end_m.end()] if end_m else text[m.start():]
        modules.append((name, body))
    if not modules:
        return None, ""
    if len(modules) == 1:
        return modules[0]
    # 多模块文件：选出未被其他模块实例化的根模块（若均未命中则回退第一个）
    for idx, (name, body) in enumerate(modules):
        inst_pat = re.compile(rf"\b{re.escape(name)}\s*(?:#\s*\([^;]*?\))?\s+[A-Za-z_][A-Za-z0-9_$]*\s*\(")
        instantiated = any(
            inst_pat.search(other_body)
            for j, (_, other_body) in enumerate(modules)
            if j != idx
        )
        if not instantiated:
            return name, body
    return modules[0]


def detect_top(path: str):
    """从 RTL 文件里猜顶层模块名（取第一个 module 声明）。"""
    return detect_rtl_interface(path).get("top")


def _extract_input_ports(module_text: str) -> list[str]:
    """提取模块输入端口名（兼容 ANSI 与非 ANSI Verilog 端口风格）。"""
    inputs: list[str] = []
    # 1) 先看模块头部 (...) 内是否有 input 声明
    header_m = re.search(r"\bmodule\s+[A-Za-z_][A-Za-z0-9_$]*\s*(?:#\s*\([^;]*?\))?\s*\(([^;]*?)\)\s*;",
                         module_text, flags=re.S)
    if header_m and re.search(r"\binput\b", header_m.group(1)):
        for seg in header_m.group(1).split(","):
            if re.search(r"\binput\b", seg):
                m = re.findall(r"[A-Za-z_][A-Za-z0-9_$]*", seg)
                if m:
                    inputs.append(m[-1])
        return inputs

    # 2) 非 ANSI 风格：从模块体里的 `input ...;` 语句提取
    for stmt in re.findall(r"\binput\b([^;]+);", module_text):
        cleaned = re.sub(r"\[[^\]]*\]", " ", stmt)
        cleaned = re.sub(r"\b(?:wire|reg|logic|signed|unsigned)\b", " ", cleaned)
        for ident in re.findall(r"[A-Za-z_][A-Za-z0-9_$]*", cleaned):
            inputs.append(ident)
    return inputs


def detect_rtl_interface(path: str) -> dict:
    """从 RTL 文件自动识别顶层、是否时序、时钟与复位信号及有效电平（用于未知/隐藏用例兜底）。"""
    info = {
        "top": None,
        "sequential": False,
        "clock": None,
        "reset": None,
        "reset_active_low": False,
    }
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return info

    text = re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
    top_name, mod_text = _select_top_module(text)
    if not top_name:
        return info
    info["top"] = top_name
    input_ports = set(_extract_input_ports(mod_text))

    sens_lists = re.findall(r"\balways(?:_ff)?\s*@\s*\(([^)]+)\)", mod_text)
    edge_pairs: list[tuple[str, str]] = []
    for sens in sens_lists:
        edge_pairs.extend(re.findall(r"\b(posedge|negedge)\s+([A-Za-z_][A-Za-z0-9_$]*)", sens))

    if not edge_pairs:
        return info

    info["sequential"] = True
    # 时钟：优先取 posedge 且非复位命名的输入端口
    for edge, sig in edge_pairs:
        if edge == "posedge" and (not input_ports or sig in input_ports) and not _RESET_NAME_RE.match(sig):
            info["clock"] = sig
            break
    if info["clock"] is None:
        for edge, sig in edge_pairs:
            if edge == "posedge" and (not input_ports or sig in input_ports):
                info["clock"] = sig
                break

    # 1) 异步复位：敏感列表里除 clock 外的边沿触发信号
    for edge, sig in edge_pairs:
        if sig != info["clock"] and (not input_ports or sig in input_ports):
            info["reset"] = sig
            info["reset_active_low"] = (edge == "negedge")
            return info

    # 2) 同步复位：always 块内首个 if 条件里的复位信号
    for cond in re.findall(r"\bif\s*\(\s*([^)]+)\)", mod_text):
        cond_s = cond.strip()
        m_neg = re.fullmatch(r"(?:!|~)\s*([A-Za-z_][A-Za-z0-9_$]*)|([A-Za-z_][A-Za-z0-9_$]*)\s*==\s*(?:1'b)?0", cond_s)
        if m_neg:
            sig = m_neg.group(1) or m_neg.group(2)
            if (not input_ports or sig in input_ports) and _RESET_NAME_RE.match(sig):
                info["reset"] = sig
                info["reset_active_low"] = True
                return info
        m_pos = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_$]*)(?:\s*==\s*(?:1'b)?1)?", cond_s)
        if m_pos:
            sig = m_pos.group(1)
            if (not input_ports or sig in input_ports) and _RESET_NAME_RE.match(sig):
                info["reset"] = sig
                info["reset_active_low"] = False
                return info

    return info


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="A 主控：RTL 优化循环")
    p.add_argument("--rtl", required=True, help="基线 RTL 文件路径")
    p.add_argument("--top", default=None,
                   help="顶层模块名；不传则自动从 RTL 里检测")
    p.add_argument("--design-id", default="", help="设计标识，同一设计保持一致")
    p.add_argument("--case", default="",
                   help="用例名，决定 runs/<case> 目录；不传则自动推断")
    p.add_argument("--backend", default="mock", choices=["mock", "custom"],
                   help="传给 D 的后端：mock 不调模型，custom 真调")
    p.add_argument("--objective", default="score", choices=["score", "area"],
                   help="最优版本目标：score 追求 0.5*面积+0.3*延时综合收益（默认），area 仅看面积")
    p.add_argument("--reasoner-fallback", action="store_true",
                   help="开启按需切换 deepseek-reasoner 兜底（默认关闭，因 reasoner 易耗尽思考 token 且耗时高）")
    p.add_argument("--no-reasoner-fallback", action="store_true",
                   help="兼容参数：关闭按需切换 deepseek-reasoner 兜底（现已默认关闭）")
    p.add_argument("--max-reasoner-calls", type=int, default=1,
                   help="启用 --reasoner-fallback 时单用例最多升级次数（默认 1，仅在尚未破零时触发）")
    p.add_argument("--workdir", default="", help="产物目录，默认 runs/<用例名>")
    p.add_argument("--max-iters", type=int, default=5, help="最多迭代轮数")
    p.add_argument("--patience", type=int, default=4,
                   help="连续多少轮没有改进就停止")
    p.add_argument("--target-area", type=float, default=None,
                   help="达到该面积即提前停止（需要 C 已接入）")
    p.add_argument("--time-budget", type=float, default=600.0,
                   help="整次运行的秒数上限")

    # ---- 延时约束 ----
    p.add_argument("--delay-limit", type=float, default=None,
                   help="延时上限；不传则由主控按基线 1.35x 自动设置护栏上限")
    p.add_argument("--delay-unit", default="ns", choices=["ns", "ps", "ltp"],
                   help="延时单位：默认 ABC 物理延时 ns（也支持 ps 或逻辑级数 ltp）")

    # ---- 传给 B 的验证配置 ----
    p.add_argument("--verify-mode", default="formal",
                   choices=["formal", "simulation", "both"],
                   help="B 的验证方式，默认形式验证")
    p.add_argument("--verify-timeout", type=float, default=120.0,
                   help="单次验证的超时秒数")
    p.add_argument("--sequential", action="store_true",
                   help="时序电路验证（未传时将自动识别）")
    p.add_argument("--clock", default=None, help="时钟信号名（未传时将自动识别）")
    p.add_argument("--reset", default=None, help="复位信号名（未传时将自动识别）")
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

    detected = detect_rtl_interface(rtl)
    stem = os.path.splitext(os.path.basename(rtl))[0]
    # 公开用例的文件都叫 rtl.v，用文件名当用例名会互相覆盖；
    # 这种通用文件名就退回到父目录名（case1..case8）。
    if stem.lower() in ("rtl", "top", "design"):
        stem = os.path.basename(os.path.dirname(rtl)) or stem
    case = args.case or stem
    top = args.top or detected.get("top") or case
    design_id = args.design_id or top
    workdir = os.path.abspath(args.workdir or os.path.join("runs", case))

    sequential = args.sequential
    clock = args.clock
    if not args.sequential and args.clock is None and detected.get("sequential"):
        sequential = True
        clock = detected.get("clock")

    reset = args.reset
    reset_active_low = args.reset_active_low
    if args.reset is None and not args.reset_active_low and detected.get("reset"):
        reset = detected.get("reset")
        reset_active_low = bool(detected.get("reset_active_low"))

    constraints = {"delay_limit": args.delay_limit,
                   "delay_unit": args.delay_unit}

    verify_config = {
        "top": top,
        "mode": args.verify_mode,
        "sequential": sequential,
        "clock": clock,
        "reset": reset,
        "reset_active_low": reset_active_low,
        "testbench": os.path.abspath(args.testbench) if args.testbench else None,
        "observed_outputs": tuple(args.observe),
        "timeout_seconds": args.verify_timeout,
        "extra_sources": tuple(os.path.abspath(p) for p in args.extra_source),
    }
    # 去掉没填的项，剩下的交给 B 的 from_mapping
    verify_config = {k: v for k, v in verify_config.items() if v is not None}

    ctrl = Controller(workdir=workdir, case=case, top=top, design_id=design_id,
                      backend=args.backend, max_iters=args.max_iters,
                      patience=args.patience, target_area=args.target_area,
                      time_budget_s=args.time_budget,
                      verify_config=verify_config,
                      objective=args.objective,
                      reasoner_fallback=(args.reasoner_fallback and not args.no_reasoner_fallback),
                      max_reasoner_calls=args.max_reasoner_calls)

    print("== 模块状态 ==")
    print(ctrl.describe_modules())
    print()
    if sequential:
        print(f"== 验证目标 == 时序电路 (clock={clock}, reset={reset}, active_low={reset_active_low}, mode={args.verify_mode})")
    else:
        print(f"== 验证目标 == 组合电路 (mode={args.verify_mode})")
    if args.delay_limit is None:
        print(f"== 延时约束 == 自动护栏（≤ 基线 {ctrl.max_delay_ratio}x {args.delay_unit}），目标={args.objective}")
    else:
        print(f"== 延时约束 == ≤ {args.delay_limit} {args.delay_unit}，目标={args.objective}")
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
