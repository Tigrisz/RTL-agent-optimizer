"""Summarize fresh B/C rechecks, falling back to gold on every missing win."""
import argparse
import json
from pathlib import Path
from hashlib import sha256
from scripts.run_opti_demo import ROOT, checked_source
from src.optimization.experiment import dump


def summarize(runs, check):
    upstream = ROOT.parent / "opti-upstream"
    manifest = json.loads((ROOT / "configs/public_cases_manifest.json").read_text())
    rev = checked_source(upstream, manifest["source_commit"])
    reports = [json.loads((r/"summary.json").read_text()) for r in runs]
    evidence = json.loads((check/"recheck.json").read_text()) if (check/"recheck.json").exists() else {
        "source_commit": rev, "results": []}
    if evidence["source_commit"] != rev or any(
            r["revision"] != rev or r.get("version") not in ("v3","v31","v32") or
            r["liberty_sha256"] != reports[0]["liberty_sha256"] or
            r["yosys"] != reports[0]["yosys"] for r in reports):
        raise ValueError("Incompatible evidence or tools")
    rows = []
    for i, case in enumerate(manifest["cases"], 1):
        trials = [x for r in reports for x in r["results"] if x["case"] == i]
        if not trials:
            continue
        gold = upstream / case["rtl_relpath"]
        if any(t.get("golden_sha256") != sha256(gold.read_bytes()).hexdigest() for t in trials):
            raise ValueError(f"Missing or mismatched source in case {i}")
        base, depth = trials[0]["baseline_area"], trials[0]["baseline_delay"]
        best = dict(case=i, baseline=base, baseline_depth=depth, area=base, depth=depth,
                    path=str(gold), source_run="original", proof=None)
        for item in evidence["results"]:
            if item["case"] != case["case_id"]:
                continue
            if (item["baseline"]["area"], item["baseline"]["delay"]) != (base,depth):
                raise ValueError("Recheck baseline changed")
            for a in item["attempts"]:
                ev = a["evaluate"]
                if not a["accepted"] or ev["delay"] > depth or ev["area"] >= best["area"]:
                    continue
                path = check/a["rtl"]
                digest = sha256(path.read_bytes()).hexdigest()
                source, trial = next(((run,t) for run, report in zip(runs,reports)
                                      if run.name == a["source_run"]
                                      for t in report["results"] if t["case"] == i), (None,None))
                if (not trial or digest != a["rtl_sha256"] or
                        sha256(Path(trial["strict_best_path"]).read_bytes()).hexdigest() != digest):
                    raise ValueError("Rechecked candidate differs from selected source")
                records = (source/trial["records"]).read_text().splitlines()
                winner = next(x for x in map(json.loads, records)
                              if x.get("candidate_path") == trial["strict_best_path"])
                best.update(area=ev["area"],depth=ev["delay"],path=str(path.resolve()),
                            strategy=winner.get("strategy_id"), inherited_from=winner.get("strategy")
                            if winner.get("strategy_id")=="archive" else None,
                            source_run=a["source_run"],proof=a["verify"]["proof_level"])
        best["gain_pct"] = 100*(1-best["area"]/base)
        rows.append(best)
    total = sum(x["baseline"] for x in rows)
    area = sum(x["area"] for x in rows)
    return dict(revision=rev,runs=[r.name for r in runs], cases=rows,
                wins=sum(x["gain_pct"]>0 for x in rows),baseline=total,area=area,
                gain_pct=100*(1-area/total),attempts=sum(t["attempts"] for r in reports for t in r["results"]),
                tokens=sum(t["tokens_reported"] for r in reports for t in r["results"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs",type=Path,nargs="+",required=True)
    parser.add_argument("--check",type=Path,required=True)
    args = parser.parse_args()
    result = summarize(args.runs,args.check)
    dump(args.check/"verified_summary.json",result)
    print(f'{result["wins"]}/{len(result["cases"])} improved, total area reduction {result["gain_pct"]:.3f}%')
