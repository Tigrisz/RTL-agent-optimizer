"""Measure D search using the team's B and C on opti_demo."""

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

from scripts.run_opti_demo import OFFICIAL, ROOT, checked_source
from src.optimization import experiment as d
from src.optimization.llm_client import load_env


def measure(index, case, session, upstream, attempts, max_tokens, mode, version="v2", budget=40000, seed=None, rename_rtl=False):
    from src.evaluation import evaluate
    from src.verification import verify

    case_root = session / case["case_id"]
    case_root.mkdir()
    os.chdir(case_root)

    def eval_adapter(rtl, top, folder, args, limit=None):
        folder.mkdir(parents=True, exist_ok=True)
        row = evaluate(str(rtl), {"top": top, "delay_limit": limit, "delay_unit": "ltp",
                                  "clock": case.get("clock"), "reset": case.get("reset")})
        if row["status"] == "success" and (row.get("area") is None or row.get("delay") is None):
            row.update(status="error", error_log="C omitted area or logic depth")
        if row["status"] == "success" and row.get("real_delay_ns") is None:
            row.update(status="error", error_log=row.get("real_delay_error") or "C omitted OpenSTA delay")
        row.update(area_unit="Nangate45 library area", delay_unit="levels")
        if row["status"] != "success":
            row.setdefault("error_log", row.get("report_path") or row["status"])
        d.dump(folder / "team_evaluation.json", row)
        return row

    def verify_adapter(golden, candidate, top, folder, args, number):
        cfg = {**case, "mode": "both", "testbench": str(upstream / case["testbench_relpath"]),
               "run_dir": str(folder), "timeout_seconds": 120}
        return verify(golden, candidate, cfg)

    d.evaluate = eval_adapter
    d.verify = verify_adapter
    args = SimpleNamespace(demo_root=upstream, case_seconds=1200, token_budget=budget,
                           yosys=os.environ["YOSYS_BIN"], mode=mode, formal=True,
                           max_depth=None, max_candidates=attempts, variant="full",
                           max_output_tokens=max_tokens, rules_only=False)
    planner = None
    if version == "v3":
        from src.optimization import v3_engine as planner
    elif version == "v31":
        from src.optimization import v31_engine as planner
        args.seed = seed
    elif version == "v32":
        from src.optimization import v32_engine as planner
        args.seed = seed
    elif version == "v33":
        from src.optimization import v33_engine as planner
        args.seed = seed
    elif version == "v34":
        from src.optimization import v34_engine as planner
        args.seed = seed
    elif version == "v35":
        from src.optimization import v35_engine as planner
    elif version in {"v4", "v4-direct"}:
        from src.optimization import v4_engine as v4
        if version == "v4":
            planner = v4
        else:
            planner = SimpleNamespace(Optimizer=v4.DirectOptimizer, select=v4.direct_select, annotate=v4.annotate)
        if rename_rtl:
            args.prepare_start = v4.renamed_start
    result = d.experiment(index, args, case_root, planner)
    actual = case_root / f"case{index}"
    records = actual / "candidates.jsonl"
    rows = [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines()] if records.exists() else []
    accepted = [r for r in rows if r["equivalent"] is True and r["timing_met"] is True
                and r.get("evaluate", {}).get("status") == "success"
                and r.get("real_delay_ns") is not None and r["area"] < result["baseline_area"]]
    ranking_base = {"area": result.get("baseline_area"), "real_delay_ns": result.get("baseline_real_delay_ns")}
    score_mode = version in {"v33", "v34", "v35"}
    if version == "v35" and any(r.get("source") != "llm" for r in rows if r["status"] == "success"):
        raise RuntimeError("V3.5 requires every generated RTL candidate to come from the model")
    if score_mode:
        accepted = [r for r in rows if planner.acceptable(r, ranking_base)]
        best_area = max(accepted, key=lambda r: planner.rank_key(r, ranking_base), default=None)
    else:
        best_area = min(accepted, key=lambda r: (r["area"], r["delay"])) if accepted else None
    result.update(
        verification_method="team B formal + official Icarus testbench",
        verified_by_team_toolchain=best_area is not None,
        valid_candidates=sum(r["equivalent"] is True for r in rows),
        area_improving_candidates=sum(r["area"] < result["baseline_area"] for r in accepted),
        strict_best_area=best_area["area"] if best_area else result.get("baseline_area"),
        strict_best_delay=best_area["delay"] if best_area else result.get("baseline_delay"),
        strict_best_real_delay_ns=(best_area.get("real_delay_ns") if best_area
                                   else result.get("baseline_real_delay_ns")),
        strict_area_gain=1 - best_area["area"] / result["baseline_area"] if best_area else 0.0,
        strict_best_path=best_area["candidate_path"] if best_area else result.get("golden"),
        selection_policy="area_sta_proxy" if score_mode else "min_area",
        selected_ppa_proxy=planner.score(best_area, ranking_base) if score_mode and best_area else 0.0,
        records=str(records.relative_to(session)),
        outcomes=[{"generation": r["status"], "generation_error": r.get("error_type"),
                   "generation_source": r.get("source"),
                   "verification": r.get("verify", {}).get("status"),
                   "verification_error": r.get("verify", {}).get("error_type"),
                   "area": r["area"], "depth": r["delay"],
                   "real_delay_ns": r.get("real_delay_ns"),
                   "real_delay_status": r.get("real_delay_status"),
                   "ppa_proxy": r.get("ppa_proxy")} for r in rows],
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cases", nargs="+", type=int, choices=range(1, 9), default=list(range(1, 9)))
    parser.add_argument("--attempts", type=int, default=6)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--mode", choices=tuple(d.MODES), default="fast")
    parser.add_argument("--version", choices=["v2","v3","v31","v32","v33","v34","v35","v4","v4-direct"], default="v2")
    parser.add_argument("--budget", type=int, default=40000)
    parser.add_argument("--inherit", nargs="+", type=Path, default=[])
    parser.add_argument("--rename-rtl", action="store_true", help="Use an equivalent identifier-renamed frontend for V4.")
    args = parser.parse_args()
    if args.rename_rtl and args.version not in {"v4", "v4-direct"}:
        parser.error("--rename-rtl requires V4")
    if args.inherit and args.version not in {"v31", "v32", "v33", "v34"}:
        parser.error("--inherit requires v31, v32, v33 or v34")
    if min(args.attempts, args.budget, args.jobs) < 1:
        parser.error("Budgets and jobs must be positive")
    load_env(ROOT / ".env.d", prefer_key=True)
    if not os.getenv("LLM_API_KEY") or not os.getenv("LLM_MODEL"):
        parser.error("Configure the project-local .env.d first.")
    upstream = ROOT.parent / "opti-upstream"
    cases = json.loads((ROOT / "configs/public_cases_manifest.json").read_text(encoding="utf-8"))
    revision = checked_source(upstream, cases["source_commit"])
    from src.optimization.v31_engine import seeds
    cache = {i: seeds(args.inherit, revision, f"case{i}") for i in args.cases}
    session = args.out.resolve()
    session.mkdir(parents=True)
    yosys = subprocess.check_output([os.environ["YOSYS_BIN"], "-V"], text=True).strip()
    src_hash = hashlib.sha256(Path(os.environ["LIB_FILE"]).read_bytes()).hexdigest()
    max_tokens = int(os.getenv("LLM_MAX_TOKENS", "4096"))
    summary = {"source": OFFICIAL, "revision": revision,
               "model_requested": os.getenv("DEEPSEEK_MODEL") or os.environ["LLM_MODEL"],
               "reasoning_effort": os.getenv("DEEPSEEK_REASONING_EFFORT"), "max_output_tokens": max_tokens,
               "yosys": yosys, "liberty_sha256": src_hash, "attempt_limit": args.attempts,
               "inherit": [str(p.resolve()) for p in args.inherit], "version": args.version, "rename_rtl": args.rename_rtl, "case_token_budget": args.budget, "search_mode": args.mode, "results": []}
    d.dump(session / "summary.json", summary)
    started = time.monotonic()
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        pending = {pool.submit(measure, i, cases["cases"][i-1], session, upstream,
                               args.attempts, max_tokens, args.mode, args.version, args.budget, cache[i][0] if cache[i] else None, args.rename_rtl): i for i in dict.fromkeys(args.cases)}
        for task in concurrent.futures.as_completed(pending):
            case = pending[task]
            try:
                result = task.result()
            except Exception as exc:
                result = {"case": case, "status": "benchmark_error", "error": str(exc)}
            summary["results"].append(result)
            summary["results"].sort(key=lambda r: r["case"])
            d.dump(session / "summary.json", summary)
            print(f"case{case} complete: {result['status']}, area gain={result.get('strict_area_gain')}", flush=True)
    summary["run_wall_seconds"] = round(time.monotonic() - started, 3)
    d.dump(session / "summary.json", summary)
    return int(any("error" in result["status"] for result in summary["results"]))


if __name__ == "__main__":
    raise SystemExit(main())
