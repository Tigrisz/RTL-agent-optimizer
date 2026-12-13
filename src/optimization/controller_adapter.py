"""Translate the team controller contract to D V5.4.1."""

import json
import os
import shutil
import time
from functools import lru_cache
from pathlib import Path

from .llm_client import load_env
from .candidate_generator import result
from .v541_engine import Optimizer, select


@lru_cache(maxsize=32)
def _session(directory, yosys):
    return Optimizer(directory, yosys=yosys)


def optimize(current_rtl, feedback=None, *, context=None, history_path=None,
             backend=None, output_dir=None, env_file=None):
    feedback = feedback or {}
    context = context or {}
    if backend not in {None, "custom"}:
        return result("error", error_type="config_error",
                      error_log="V5.4.1 requires the custom model backend.")
    directory = Path(output_dir or (
        Path(history_path).parent / "candidates" if history_path else
        os.getenv("D_OUTDIR", "runs/d_candidates"))).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    load_env(env_file or os.getenv("D_ENV_FILE", ".env.d"), prefer_key=True)
    load_env(".env")
    yosys = os.getenv("YOSYS_BIN", "yosys")
    optimizer = _session(str(directory), yosys)
    source = Path(current_rtl).resolve()
    top = context.get("top") or feedback.get("top")
    started = time.monotonic()
    if not shutil.which(yosys):
        return result("error", error_type="missing_yosys", error_log="Set YOSYS_BIN to the configured Yosys executable.")
    constraints = context.get("constraints") or {}
    baseline = feedback.get("baseline") or {}
    route = "repair" if feedback.get("repair") and feedback.get("reference_rtl") else "explore"
    golden = baseline.get("rtl") or feedback.get("golden_rtl")
    request = {
        "route": route,
        **feedback, "top": top,
        "golden_rtl": golden,
        "run_id": context.get("design_id") or feedback.get("run_id") or str(directory),
        "last": {"verify": feedback.get("verify"), "evaluate": feedback.get("evaluate")},
        "delay_limit": constraints.get("delay_limit"), "delay_unit": constraints.get("delay_unit"),
        "baseline": baseline.get("evaluate", baseline) or {},
    }
    if golden and "history" in feedback:
        parent = select(feedback["history"], {"candidate_path": golden}, request)
        source = Path(parent["candidate_path"]).resolve()
    generated = optimizer.optimize(source, request)

    generated.update(route=request["route"], parent_path=str(source), family=request.get("family"),
                     opportunities=request.get("opportunities", []),
                     mapped_evidence=request.get("mapped_evidence"))
    candidate_id = generated.get("candidate_id")
    record = {
        **generated, "run_id": candidate_id, "is_mock": False,
        "feedback_is_mock": bool(feedback.get("is_mock")),
        "is_duplicate": generated.get("error_type") == "duplicate",
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "record_path": str(directory / candidate_id / "generation.json") if candidate_id else None,
    }
    if record["record_path"]:
        Path(record["record_path"]).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record
