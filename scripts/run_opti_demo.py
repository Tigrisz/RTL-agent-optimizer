"""Run the team's A/B/C pipeline with D v2 against the upstream course checkout."""

import argparse
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from src.controller.loop import Controller
from src.optimization.llm_client import load_env


ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = "https://github.com/alex00153/opti_demo"


def checked_source(demo, expected):
    def git(*args):
        return subprocess.check_output(["git", "-c", "core.autocrlf=true", "-c", "core.filemode=false",
                                        "-C", str(demo), *args], text=True).strip()

    remote = git("remote", "get-url", "origin").removesuffix(".git").rstrip("/")
    if remote != OFFICIAL:
        raise ValueError(f"Use the HTTPS clone of {OFFICIAL} for --demo-root.")
    rev = git("rev-parse", "HEAD")
    if not rev.startswith(expected) or git("status", "--porcelain", "--", "case"):
        raise ValueError(f"Expected a clean upstream case tree at {expected}, found {rev}.")
    return rev


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo-root", type=Path, default=ROOT.parent / "opti-upstream")
    parser.add_argument("--cases", nargs="+", type=int, choices=range(1, 9), default=list(range(1, 9)))
    parser.add_argument("--backend", choices=("mock", "rules", "custom"), default="mock")
    parser.add_argument("--max-iters", type=int)
    parser.add_argument("--delay-limit", type=float, help="optional maximum Yosys logic depth in levels")
    parser.add_argument("--verify-timeout", type=float, default=120)
    parser.add_argument("--out", type=Path, default=ROOT / "runs/local")
    args = parser.parse_args()
    max_iters = args.max_iters if args.max_iters is not None else (1 if args.backend == "mock" else 5)
    if max_iters < 1:
        parser.error("--max-iters must be positive.")
    try:
        manifest = json.loads((ROOT / "configs/public_cases_manifest.json").read_text(encoding="utf-8"))
        demo = args.demo_root.resolve()
        revision = checked_source(demo, manifest["source_commit"])
        if args.backend == "custom":
            load_env(os.getenv("D_ENV_FILE", str(ROOT / ".env.d")), prefer_key=True)
            load_env(ROOT / ".env")
            if not ((os.getenv("DEEPSEEK_API_KEY") or os.getenv("LLM_API_KEY")) and
                    (os.getenv("DEEPSEEK_MODEL") or os.getenv("LLM_MODEL"))):
                parser.error("custom requires a configured course API key and model in .env.d or D_ENV_FILE.")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    session = args.out.resolve() / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:6])
    session.mkdir(parents=True)
    summary = {"source_repo": OFFICIAL, "source_commit": revision, "backend": args.backend,
               "run_directory": str(session), "cases": []}
    broken = False
    for index in dict.fromkeys(args.cases):
        case = manifest["cases"][index - 1]
        name = case["case_id"]
        cfg = {**case, "mode": "both", "testbench": str(demo / case["testbench_relpath"]),
               "timeout_seconds": args.verify_timeout}
        ctrl = Controller(str(session / name), name, case["top"], f"{revision}:{name}",
                          backend=args.backend, max_iters=max_iters, verify_config=cfg)
        if ctrl.opt_note or not ctrl.verifier or not ctrl.evaluator:
            parser.exit(2, ctrl.describe_modules() + "\n")
        state = ctrl.run(str(demo / case["rtl_relpath"]), parameters=case.get("parameters"),
                         constraints={"delay_limit": args.delay_limit, "delay_unit": "ltp"})
        baseline = state.baseline["evaluate"] or {}
        ran_all = any(r["verify_status"] == "success" and r["eval_status"] == "success"
                      and r["area"] is not None and r["delay"] is not None
                      and r["real_delay_ns"] is not None for r in state.records)
        broken |= baseline.get("real_delay_ns") is None or any(
            r["eval_status"] == "success" and r["real_delay_ns"] is None for r in state.records)
        if args.backend == "mock":
            broken |= not ran_all or baseline.get("area") is None or baseline.get("delay") is None
        if args.backend == "custom":
            broken |= not any(r["status"] == "success" for r in state.records)
        summary["cases"].append({"case": name, "baseline_area": baseline.get("area"),
                                 "baseline_ltp": baseline.get("delay"), "all_stages": ran_all,
                                 "baseline_real_delay_ns": baseline.get("real_delay_ns"),
                                 "best_real_delay_ns": (state.best.get("evaluate") or {}).get("real_delay_ns"),
                                 "real_delay_status": baseline.get("real_delay_status"),
                                 "decisions": [r["decision"] for r in state.records],
                                 "accepted": sum(r["decision"] == "accepted" for r in state.records),
                                 "run": f"{name}/run.json"})
        (session / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Summary: {session / 'summary.json'}")
    return int(broken)


if __name__ == "__main__":
    raise SystemExit(main())
