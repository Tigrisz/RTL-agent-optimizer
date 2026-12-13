"""D V5.4.1: V5.4 search using team C's ABC stime measurements."""
import json
import math
from pathlib import Path

from . import v54_engine as previous

METHOD = "ABC stime -p (Nangate45, pre-layout)"
C_REVISION = "8303cfd3bc4c32e1ec20b5d04f2713dbe44515d9"
logic_depth_limit = False


def metrics(row, limit=None):
    """Keep C's native fields. real_delay_ns is a compatibility alias, never an input."""
    result = dict(row)
    ns = row.get("delay")
    area = row.get("area")
    if row.get("status") == "success":
        if ("delay_ltp" not in row or not all(isinstance(v, (int, float)) and
                math.isfinite(v) and v >= 0 for v in (ns, area))):
            result.update(status="error", error_log="Missing or invalid C4 area/delay (ns)")
        elif limit is not None and row.get("timing_met") is None:
            result.update(status="error", error_log="C4 omitted constrained timing verdict")
    ok = result.get("status") == "success"
    path = row.get("report_path")
    if path:
        result["report_path"] = str(Path(path).resolve())
    if not ok:
        result.update(area=None, delay=None, delay_ltp=None, timing_met=None)
        result.setdefault("error_log", path or "C4 evaluation failed")
    result.update(delay_unit="ns", area_unit="um^2", real_delay_ns=ns if ok else None,
                  real_delay_method=METHOD, real_delay_report_path=result.get("report_path"),
                  real_delay_status=result.get("status"), c_revision=C_REVISION)
    return result


def evaluate(rtl, constraints):
    from src.evaluation.evaluator_c4 import evaluate as evaluate_c4

    limit = constraints.get("delay_limit")
    config = {"delay_limit": limit, "delay_unit": constraints.get("delay_unit") or "ps"}
    return metrics(evaluate_c4(str(Path(rtl).resolve()), config), limit)


def _view(row):
    # External C callers may provide only the native result nested under evaluate.
    ev = row.get("evaluate") or row
    # An older evaluator uses delay for logic depth. Never rank it as nanoseconds.
    ns = ev.get("delay") if "delay_ltp" in ev and ev.get("status", "success") == "success" else None
    return dict(row, area=ev.get("area"), real_delay_ns=ns,
                timing_met=ev.get("timing_met", row.get("timing_met")))


def score(row, base):
    return previous.score(_view(row), _view(base))


def rank_key(row, base):
    return previous.rank_key(_view(row), _view(base))


def acceptable(row, base):
    return previous.acceptable(_view(row), _view(base))


def stop_search(history, baseline):
    return previous.stop_search([_view(r) for r in history], _view(baseline))


def select(history, baseline, feedback):
    context = dict(feedback, baseline=_view(feedback["baseline"]))
    parent = previous.select([_view(r) for r in history], baseline, context)
    feedback.update({k: context[k] for k in ("route", "last", "temperature")})
    return parent


annotate = previous.annotate


class Optimizer(previous.Optimizer):
    def plan(self, src, profile, feedback):
        base = feedback.get("baseline") or {}
        history = feedback.get("history") or []
        context = dict(feedback, baseline=_view(base), history=[_view(r) for r in history],
                       delay_unit=feedback.get("delay_unit") or "ps")
        name, advice, prompt = super().plan(src, profile, context)
        evidence = {
            "area_um2": base.get("area"), "delay_ns": base.get("delay"),
            "delay_ltp": base.get("delay_ltp"), "timing_met": base.get("timing_met"),
        }
        if history:
            recent = history[-1].get("evaluate") or {}
            evidence["last"] = {k: recent.get(k) for k in ("area", "delay", "delay_ltp", "timing_met")}
        context.setdefault("mapped_evidence", {})["abc_stime"] = evidence
        for key in ("mapped_evidence", "family", "opportunities"):
            feedback[key] = context[key]
        info = ("C4: delay is ABC stime -p in ns; delay_ltp is diagnostic logic depth only. "
                "Optimize area and delay, respecting any supplied time limit. "
                "Declare the top module first, before any helper modules. "
                "Delay excludes clock-to-Q, setup and interconnect. "
                + json.dumps(evidence, separators=(",", ":")) + "\n")
        # Update the inherited objective, leaving all design identifiers intact.
        prompt = (prompt.replace("OpenSTA_delay_saving_fraction", "ABC_stime_delay_saving_fraction", 1)
                  .replace("Nangate45 and OpenSTA.", "Nangate45 and ABC stime.", 1)
                  .replace("Nangate45 area and OpenSTA delay.", "Nangate45 area and ABC stime delay.", 1))
        return name, advice, info + prompt
