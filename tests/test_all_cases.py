import sys
from pathlib import Path

# 确保能导入 evaluator
sys.path.append(str(Path(__file__).resolve().parent.parent / "src"))
from evaluation.evaluator import evaluate


def run_all_cases():
    cases_root = Path(__file__).resolve().parent.parent / "benchmarks" / "public" / "opti_cases"
    case_dirs = sorted([d for d in cases_root.iterdir() if d.is_dir() and d.name.startswith("case")])

    if not case_dirs:
        print("❌ 未找到任何 case 目录，请确认 benchmarks/public/opti_cases/ 是否存在。")
        return

    print(f"🔍 共发现 {len(case_dirs)} 个 case，开始批量评估...\n")
    print(f"{'Case':<8} {'状态':<8} {'面积(µm²)':<12} {'延时(ns)':<10} {'级数(ltp)':<10} {'寄存器占比':<10} {'报告路径'}")
    print("-" * 96)

    summary = []
    for case_dir in case_dirs:
        rtl_path = case_dir / "rtl.v"
        if not rtl_path.exists():
            print(f"{case_dir.name:<8} {'❌ 缺少rtl.v'}")
            continue

        constraints = {"delay_limit": None, "delay_unit": "ns"}
        try:
            result = evaluate(str(rtl_path), constraints)
        except Exception as exc:
            print(f"{case_dir.name:<8} {'❌ 异常':<8} {exc}")
            continue

        status = result.get("status", "unknown")
        area = result.get("area")
        delay = result.get("delay")
        ltp = result.get("delay_ltp")
        seq_ratio = result.get("seq_area_ratio")
        report_path = result.get("report_path", "")

        area_str = f"{area:.3f}" if area is not None else "N/A"
        delay_str = f"{delay:.4f}" if delay is not None else "N/A"
        ltp_str = str(ltp) if ltp is not None else "N/A"
        seq_str = f"{seq_ratio * 100:.2f}%" if seq_ratio is not None else "N/A"
        print(f"{case_dir.name:<8} {status:<8} {area_str:<12} {delay_str:<10} {ltp_str:<10} {seq_str:<10} {report_path}")

        summary.append({
            "case": case_dir.name,
            "status": status,
            "area": area,
            "delay": delay,
            "delay_ltp": ltp,
        })

    print("\n" + "=" * 96)
    success_count = sum(1 for s in summary if s["status"] == "success")
    print(f"📊 汇总: 共 {len(summary)} 个 case，成功 {success_count} 个，失败 {len(summary) - success_count} 个")

    if success_count > 0:
        areas = [s["area"] for s in summary if s["area"] is not None]
        delays = [s["delay"] for s in summary if s["delay"] is not None]
        ltps = [s["delay_ltp"] for s in summary if s["delay_ltp"] is not None]
        if areas:
            print(f"   面积范围: {min(areas):.3f} ~ {max(areas):.3f} µm²")
        if delays:
            print(f"   物理延时范围: {min(delays):.4f} ~ {max(delays):.4f} ns")
        if ltps:
            print(f"   逻辑级数范围: {min(ltps)} ~ {max(ltps)} ltp")


if __name__ == "__main__":
    run_all_cases()
