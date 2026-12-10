"""Measure D v2, v3, v3.1 or v3.2 search using the team's B and C on opti_demo."""

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

from scripts.run_opti_demo import OFFICIAL, ROOT, checked_source
from src.optimization import experiment as d
from src.optimization.llm_client import load_env


def measure(index, case, session, upstream, attempts, max_tokens, mode, version="v2", budget=40000, seed=None):
    from src.evaluation import evaluate
    from src.verification import verify

    case_root = session / case["case_id"]
    case_root.mkdir()
    os.chdir(case_root)

    def eval_adapter(rtl, top, folder, args, limit=None):
        folder.mkdir(parents=True, exist_ok=True)
        row = evaluate(str(rtl), {"top": top, "delay_limit": limit, "delay_unit": "ltp"})
        if row["status"] == "success" and (row.get("area") is None or row.get("delay") is None):
            row.update(status="error", error_log="C omitted area or logic depth")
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
    result = d.experiment(index, args, case_root, planner)
    actual = case_root / f"case{index}"
    records = actual / "candidates.jsonl"
    rows = [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines()] if records.exists() else []
    accepted = [r for r in rows if r["equivalent"] is True and r["timing_met"] is True
                and r["area"] < result["baseline_area"]]
    best_area = min(accepted, key=lambda r: (r["area"], r["delay"])) if accepted else None
    result.update(
        verification_method="team B formal + official Icarus testbench",
        verified_by_team_toolchain=best_area is not None,
        valid_candidates=sum(r["equivalent"] is True for r in rows),
        area_improving_candidates=len(accepted),
        strict_best_area=best_area["area"] if best_area else result.get("baseline_area"),
        strict_best_delay=best_area["delay"] if best_area else result.get("baseline_delay"),
        strict_area_gain=1 - best_area["area"] / result["baseline_area"] if best_area else 0.0,
        strict_best_path=best_area["candidate_path"] if best_area else result.get("golden"),
        records=str(records.relative_to(session)),
        outcomes=[{"generation": r["status"], "generation_error": r.get("error_type"),
                   "verification": r.get("verify", {}).get("status"),
                   "verification_error": r.get("verify", {}).get("error_type"),
                   "area": r["area"], "depth": r["delay"]} for r in rows],
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cases", nargs="+", type=int, choices=range(1, 9), default=list(range(1, 9)))
    parser.add_argument("--attempts", type=int, default=6)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--mode", choices=tuple(d.MODES), default="fast")
    parser.add_argument("--version", choices=["v2","v3","v31","v32"], default="v2")
    parser.add_argument("--budget", type=int, default=40000)
    parser.add_argument("--inherit", nargs="+", type=Path, default=[])
    args = parser.parse_args()
    if args.inherit and args.version not in {"v31", "v32"}:
        parser.error("--inherit requires v31 or v32")
    if min(args.attempts, args.budget, args.jobs) < 1:
        parser.error("Budgets and jobs must be positive")
    load_env(ROOT / ".env.d")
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
    summary = {"source": OFFICIAL, "revision": revision, "model_requested": os.environ["LLM_MODEL"],
               "yosys": yosys, "liberty_sha256": src_hash, "attempt_limit": args.attempts,
               "inherit": [str(p.resolve()) for p in args.inherit], "version": args.version, "case_token_budget": args.budget, "search_mode": args.mode, "results": []}
    d.dump(session / "summary.json", summary)
    max_tokens = int(os.getenv("LLM_MAX_TOKENS", "4096"))
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        pending = {pool.submit(measure, i, cases["cases"][i-1], session, upstream,
                               args.attempts, max_tokens, args.mode, args.version, args.budget, cache[i][0] if cache[i] else None): i for i in dict.fromkeys(args.cases)}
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
    return int(any("error" in result["status"] for result in summary["results"]))


if __name__ == "__main__":
    raise SystemExit(main())
