"""Summarize fresh B/C rechecks, falling back to gold on every missing win."""
import argparse
import json
from pathlib import Path
from hashlib import sha256
from scripts.run_opti_demo import ROOT, checked_source
from src.optimization.experiment import dump
from src.optimization.v33_engine import ppa_proxy


def summarize(runs, check):
    upstream = ROOT.parent / "opti-upstream"
    manifest = json.loads((ROOT / "configs/public_cases_manifest.json").read_text())
    rev = checked_source(upstream, manifest["source_commit"])
    reports = [json.loads((r/"summary.json").read_text()) for r in runs]
    evidence = json.loads((check/"recheck.json").read_text()) if (check/"recheck.json").exists() else {
        "source_commit": rev, "results": []}
    if evidence["source_commit"] != rev or any(
            r["revision"] != rev or r.get("version") not in ("v3","v31","v32","v33","v34","v35","v4","v4-direct") or
            r["liberty_sha256"] != reports[0]["liberty_sha256"] or
            r["yosys"] != reports[0]["yosys"] or
            r.get("rename_rtl", False) != reports[0].get("rename_rtl", False) for r in reports):
        raise ValueError("Incompatible evidence or tools")
    score_versions = {"v33", "v34", "v35"}
    score_mode = reports[0]["version"] in score_versions
    if any((r["version"] in score_versions) != score_mode for r in reports):
        raise ValueError("Use separate reports for combined-score and minimum-area selection")
    if any(r["version"] == "v35" for r in reports) and any(r["version"] != "v35" for r in reports):
        raise ValueError("V3.5 reports require model-generated candidates only")
    rows = []
    for i, case in enumerate(manifest["cases"], 1):
        trials = [x for r in reports for x in r["results"] if x["case"] == i]
        if not trials:
            continue
        gold = upstream / case["rtl_relpath"]
        if any(t.get("golden_sha256") != sha256(gold.read_bytes()).hexdigest() for t in trials):
            raise ValueError(f"Missing or mismatched source in case {i}")
        base, depth = trials[0]["baseline_area"], trials[0]["baseline_delay"]
        baseline_ns = trials[0].get("baseline_real_delay_ns")
        best = dict(case=i, baseline=base, baseline_depth=depth, area=base, depth=depth,
                    baseline_real_delay_ns=baseline_ns, real_delay_ns=baseline_ns,
                    real_delay_method=trials[0].get("real_delay_method"),
                    path=str(gold), source_run="original", generation_source="original", proof=None, ppa_proxy=0.0)
        for item in evidence["results"]:
            if item["case"] != case["case_id"]:
                continue
            if (item["baseline"]["area"], item["baseline"]["delay"]) != (base,depth):
                raise ValueError("Recheck baseline changed")
            if item["baseline"].get("real_delay_ns") is not None:
                baseline_ns = item["baseline"]["real_delay_ns"]
                best.update(baseline_real_delay_ns=baseline_ns,
                            real_delay_method=item["baseline"].get("real_delay_method"))
                if best["source_run"] == "original":
                    best["real_delay_ns"] = baseline_ns
            for a in item["attempts"]:
                ev = a["evaluate"]
                if not a["accepted"]:
                    continue
                score = ppa_proxy(ev.get("area"), ev.get("real_delay_ns"), base, baseline_ns)
                improved = ((score is not None and score > best["ppa_proxy"]) if score_mode
                            else ev["area"] < best["area"])
                if not improved:
                    continue
                path = check/a["rtl"]
                digest = sha256(path.read_bytes()).hexdigest()
                source, trial = next(((run,t) for run, report in zip(runs,reports)
                                      if run.name == a["source_run"]
                                      for t in report["results"] if t["case"] == i), (None,None))
                if (not trial or digest != a["rtl_sha256"] or
                        sha256(Path(trial["strict_best_path"]).read_bytes()).hexdigest() != digest):
                    raise ValueError("Rechecked candidate differs from selected source")
                limit = trial.get("delay_limit", depth)
                if limit is not None and ev["delay"] > limit:
                    continue
                records = (source/trial["records"]).read_text().splitlines()
                winner = next(x for x in map(json.loads, records)
                              if x.get("candidate_path") == trial["strict_best_path"])
                if reports[0]["version"] == "v35" and winner.get("source") != "llm":
                    raise ValueError("V3.5 candidate provenance differs from model generation")
                best.update(area=ev["area"],depth=ev["delay"],path=str(path.resolve()),
                            real_delay_ns=ev.get("real_delay_ns"), ppa_proxy=score,
                            generation_source=winner.get("source"),
                            provider_model=winner.get("provider_model"),
                            model_requested=next(
                                (meta.get("model_requested") for run, meta in zip(runs, reports) if run == source), None),
                            strategy=winner.get("strategy_id"), inherited_from=winner.get("strategy")
                            if winner.get("strategy_id")=="archive" else None,
                            source_run=a["source_run"],proof=a["verify"]["proof_level"])
        best["gain_pct"] = 100*(1-best["area"]/base)
        best["real_delay_gain_pct"] = (100*(1-best["real_delay_ns"]/baseline_ns)
                                      if baseline_ns and best["real_delay_ns"] is not None else None)
        best["search_attempts"] = sum(t["attempts"] for t in trials)
        best["valid_candidates"] = sum(t.get("valid_candidates", 0) for t in trials)
        best["search_tokens"] = sum(t["tokens_reported"] for t in trials)
        best["search_seconds"] = round(sum(t["runtime_seconds"] for t in trials), 3)
        case_evidence = next((x for x in evidence["results"] if x["case"] == case["case_id"]), {})
        best["recheck_seconds"] = case_evidence.get("recheck_seconds")
        rows.append(best)
    total = sum(x["baseline"] for x in rows)
    area = sum(x["area"] for x in rows)
    delay_gains = [x["real_delay_gain_pct"] for x in rows if x["real_delay_gain_pct"] is not None]
    return dict(revision=rev,runs=[r.name for r in runs], cases=rows,
                models=sorted({r["model_requested"] for r in reports if r.get("model_requested")}),
                wins=sum(x["source_run"] != "original" for x in rows), baseline=total, area=area,
                area_wins=sum(x["gain_pct"] > 0 for x in rows),
                real_delay_wins=sum(gain > 0 for gain in delay_gains),
                mean_real_delay_gain_pct=sum(delay_gains) / len(delay_gains) if delay_gains else None,
                positive_ppa_wins=sum((x["ppa_proxy"] or 0) > 1e-7 for x in rows),
                mean_ppa_proxy=sum(x["ppa_proxy"] or 0 for x in rows) / len(rows),
                sum_case_seconds=sum(t["runtime_seconds"] for r in reports for t in r["results"]),
                run_wall_seconds=[r.get("run_wall_seconds") for r in reports],
                recheck_wall_seconds=evidence.get("wall_seconds"),
                gain_pct=100*(1-area/total),attempts=sum(t["attempts"] for r in reports for t in r["results"]),
                tokens=sum(t["tokens_reported"] for r in reports for t in r["results"]),
                unknown_usage_calls=sum(t.get("unknown_usage_calls", 0) for r in reports for t in r["results"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs",type=Path,nargs="+",required=True)
    parser.add_argument("--check",type=Path,required=True)
    args = parser.parse_args()
    result = summarize(args.runs,args.check)
    dump(args.check/"verified_summary.json",result)
    print(f'{result["wins"]}/{len(result["cases"])} improved, total area reduction {result["gain_pct"]:.3f}%')
