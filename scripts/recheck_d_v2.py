"""Re-verify selected RTL from completed D runs and remeasure it against upstream."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import time

from scripts.run_opti_demo import ROOT, checked_source
from src.optimization.experiment import dump
from src.optimization.v33_engine import ppa_proxy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", nargs="+", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--best-only", action="store_true", help="Recheck only the smallest eligible design per case.")
    args = parser.parse_args()

    from src.evaluation import evaluate
    from src.verification import verify

    runs = [(run.resolve(), json.loads((run / "summary.json").read_text(encoding="utf-8")))
            for run in args.runs]
    out = args.out.resolve()
    out.mkdir(parents=True)
    manifest = json.loads((ROOT / "configs/public_cases_manifest.json").read_text(encoding="utf-8"))
    upstream = ROOT.parent / "opti-upstream"
    revision = checked_source(upstream, manifest["source_commit"])
    os.chdir(out)
    results = []
    started = time.monotonic()
    for number, config in enumerate(manifest["cases"], 1):
        ranked = [(row, run) for run, meta in runs for row in meta["results"]
                  if meta["revision"] == revision and row["case"] == number
                  and (row.get("selected_ppa_proxy", 0) > 0 if row.get("selection_policy") == "area_sta_proxy"
                       else row.get("strict_area_gain", 0) > 0)]
        ranked.sort(key=lambda item: (
            -item[0].get("selected_ppa_proxy", 0), item[0]["strict_best_area"], item[0]["strict_best_delay"]
        ))
        if args.best_only:
            ranked = ranked[:1]
        if not ranked:
            continue
        case_started = time.monotonic()
        golden = upstream / config["rtl_relpath"]
        timing_config = {key: config.get(key) for key in ("top", "clock", "reset")}
        baseline = evaluate(str(golden), timing_config)
        cap = baseline.get("delay")
        if (baseline["status"] != "success" or cap is None or baseline.get("area") is None
                or baseline.get("real_delay_ns") is None):
            raise RuntimeError(f"Baseline evaluation failed for {config['case_id']}: "
                               f"{baseline.get('real_delay_error') or baseline.get('report_path')}")
        attempts = []
        for index, (winner, run) in enumerate(ranked, 1):
            folder = out / config["case_id"] / f"attempt_{index}"
            folder.mkdir(parents=True)
            rtl = folder / "candidate.v"
            shutil.copyfile(winner["strict_best_path"], rtl)
            verify_cfg = {**config, "mode": "both", "run_dir": folder / "verification",
                          "testbench": upstream / config["testbench_relpath"]}
            result = verify(golden, rtl, verify_cfg)
            limit = winner["delay_limit"] if "delay_limit" in winner else cap
            metrics = evaluate(str(rtl), {**timing_config, "delay_limit": limit, "delay_unit": "ltp"}) if (
                result["equivalent"] is True and result["status"] == "success") else {}
            score = ppa_proxy(metrics.get("area"), metrics.get("real_delay_ns"),
                              baseline["area"], baseline["real_delay_ns"])
            improved = (score is not None and score > 1e-7) if winner.get("selection_policy") == "area_sta_proxy" else (
                metrics.get("area") is not None and metrics["area"] < baseline["area"]
            )
            timing_ok = metrics.get("timing_met") is True if limit is not None else metrics.get("timing_met") is not False
            accepted = bool(metrics.get("status") == "success" and timing_ok
                            and metrics.get("real_delay_ns") is not None
                            and improved)
            attempts.append({"source_run": run.name, "rtl": str(rtl.relative_to(out)),
                             "rtl_sha256": hashlib.sha256(rtl.read_bytes()).hexdigest(),
                             "verify": result, "evaluate": metrics, "accepted": accepted,
                             "ppa_proxy": score,
                             "area_gain": 1 - metrics["area"] / baseline["area"] if accepted else None})
        results.append({"case": config["case_id"], "baseline": baseline, "attempts": attempts,
                        "recheck_seconds": round(time.monotonic() - case_started, 3)})
        dump(out / "recheck.json", {"source_commit": revision, "results": results,
                                   "wall_seconds": round(time.monotonic() - started, 3)})
    return int(any(not any(item["accepted"] for item in case["attempts"]) for case in results))


if __name__ == "__main__":
    raise SystemExit(main())
