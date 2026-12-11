"""Translate the team controller contract to the selected D optimizer."""

import json
import os
import shutil
import time
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from .llm_client import load_env
from .v2_engine import Optimizer, result


@lru_cache(maxsize=32)
def _session(directory, yosys, enable_model, engine):
    if engine == "v4":
        from .v4_engine import Optimizer as V4
        return V4(directory, yosys=yosys, enable_llm=enable_model)
    if engine == "v33":
        from .v33_engine import Optimizer as V33
        return V33(directory, yosys=yosys, enable_llm=enable_model)
    if engine == "v34":
        from .v34_engine import Optimizer as V34
        return V34(directory, yosys=yosys, enable_llm=enable_model)
    if engine == "v35":
        from .v35_engine import Optimizer as V35
        return V35(directory, yosys=yosys, enable_llm=enable_model)
    if engine == "v32":
        from .v32_engine import Optimizer as V32
        return V32(directory, yosys=yosys, enable_llm=enable_model)
    if engine == "v31":
        from .v31_engine import Optimizer as V31
        return V31(directory, yosys=yosys, enable_llm=enable_model)
    if engine == "v3":
        from .v3_engine import Optimizer as V3
        return V3(directory, yosys=yosys, enable_llm=enable_model)
    return Optimizer(directory, yosys=yosys, enable_llm=enable_model)


def optimize(current_rtl, feedback=None, *, context=None, history_path=None,
             backend=None, output_dir=None, env_file=None):
    feedback = feedback or {}
    context = context or {}
    directory = Path(output_dir or (
        Path(history_path).parent / "candidates" if history_path else
        os.getenv("D_OUTDIR", "runs/d_candidates"))).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if backend is None:
        backend = "custom"
    if backend not in {"mock", "rules", "custom"}:
        return result("error", error_type="config_error", error_log=f"Unsupported backend: {backend}")
    engine = os.getenv("D_ENGINE", "v2").lower()
    if engine == "v35" and backend != "custom":
        return result("error", error_type="config_error", error_log="V3.5 requires the custom model backend.")
    if backend == "custom":
        load_env(env_file or os.getenv("D_ENV_FILE", ".env.d"), prefer_key=True)
        load_env(".env")
    yosys = os.getenv("YOSYS_BIN", "yosys")
    optimizer = _session(str(directory), yosys, backend == "custom", engine)
    source = Path(current_rtl).resolve()
    top = context.get("top") or feedback.get("top")
    started = time.monotonic()
    if not shutil.which(yosys):
        return result("error", error_type="missing_yosys", error_log="Set YOSYS_BIN to the configured Yosys executable.")
    if backend == "mock":
        # Exercise D's real Yosys analysis and A/B/C with an identity candidate.
        profile = optimizer.profile(source, top)
        if profile["netlist_status"] != "success":
            return result("error", is_mock=True, error_type="parent_analysis_error",
                          error_log=profile.get("error") or "Cannot resolve top module.")
        key = uuid4().hex
        folder = directory / key
        folder.mkdir()
        candidate = folder / ("candidate" + source.suffix)
        shutil.copyfile(source, candidate)
        (folder / "analysis.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
        generated = result("success", candidate_path=str(candidate), candidate_id=key,
                           strategy="smoke_identity", source="mock")
    else:
        constraints = context.get("constraints") or {}
        baseline = feedback.get("baseline") or {}
        route = "repair" if feedback.get("repair") and feedback.get("reference_rtl") else "explore"
        golden = baseline.get("rtl") or feedback.get("golden_rtl")
        if engine in {"v34", "v35"} and route == "explore" and golden:
            # A hands back the current winner. Keep enumerating independent
            # rewrites of the original circuit before refining that winner.
            source = Path(golden).resolve()
        generated = optimizer.optimize(source, {
            "route": route,
            **feedback, "top": top,
            "golden_rtl": golden,
            "run_id": context.get("design_id") or feedback.get("run_id") or str(directory),
            "last": {"verify": feedback.get("verify"), "evaluate": feedback.get("evaluate")},
            "delay_limit": constraints.get("delay_limit"), "delay_unit": constraints.get("delay_unit"),
            "baseline": baseline.get("evaluate", baseline),
        })
    candidate_id = generated.get("candidate_id")
    record = {
        **generated, "run_id": candidate_id, "is_mock": backend == "mock",
        "feedback_is_mock": bool(feedback.get("is_mock")),
        "is_duplicate": generated.get("error_type") == "duplicate",
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "record_path": str(directory / candidate_id / "generation.json") if candidate_id else None,
    }
    if record["record_path"]:
        Path(record["record_path"]).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record
