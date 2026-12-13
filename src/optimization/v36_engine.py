"""Use mapped timing and area evidence to guide model-only RTL search."""

import json
from pathlib import Path
import re

from . import v35_engine

score = v35_engine.score
rank_key = v35_engine.rank_key
acceptable = v35_engine.acceptable
logic_depth_limit = False


def read_log(path):
    if path:
        try:
            return Path(path).read_text(errors="replace")
        except OSError:
            pass
    return ""


def mapped_areas(metrics):
    areas = metrics.get("cell_area")
    if areas:
        return areas
    report = read_log(metrics.get("report_path"))
    last_stat = report.rsplit("Chip area for module", 1)[0].rsplit("===", 1)[-1]
    rows = re.findall(r"(?m)^\s*\d+\s+([\d.Ee+-]+)\s+([\w$]+_X\d+)\s*$", last_stat)
    return {cell: float(area) for area, cell in rows}


def worst_path(metrics):
    by_class = metrics.get("real_delay_paths_ns") or {}
    if not by_class:
        return None
    kind = max(by_class, key=by_class.get)
    report = read_log(metrics.get("real_delay_report_path"))
    sections = re.split(r"(?m)^RTL_DELAY_NS (\w+) [^\n]*\n", report)
    for label, block in zip(sections[1::2], sections[2::2]):
        if label != kind:
            continue
        start = re.search(r"(?m)^Startpoint: (\S+)", block)
        end = re.search(r"(?m)^Endpoint: (\S+)", block)
        if not start or not end:
            continue
        data = block.split("data arrival time", 1)[0]
        gates = re.findall(r"(?m)^\s*([\d.]+)\s+[\d.]+\s+[v^]\s+\S+/\S+\s+\((\w+_X\d+)\)", data)
        slow = sorted(((float(ns), gate) for ns, gate in gates), reverse=True)[:4]
        return dict(kind=kind, ns=by_class[kind], start=start[1], end=end[1],
                    stages=len(gates), largest_arcs_ns=slow)
    return dict(kind=kind, ns=by_class[kind])


def describe(metrics, base_areas):
    areas = mapped_areas(metrics)
    summary = dict(area=metrics.get("area"), critical_path=worst_path(metrics),
                   largest_area=sorted(areas.items(), key=lambda item: -item[1])[:5])
    if areas and base_areas:
        changes = [(k, round(areas.get(k, 0) - base_areas.get(k, 0), 3))
                   for k in areas.keys() | base_areas.keys()]
        summary["area_change_from_original"] = sorted(
            (item for item in changes if item[1]), key=lambda item: (-abs(item[1]), item[0])
        )[:5]
    return summary


class Optimizer(v35_engine.Optimizer):
    def plan(self, src, profile, feedback):
        strategy, label, prompt = super().plan(src, profile, feedback)
        baseline = feedback.get("baseline") or {}
        original = mapped_areas(baseline)
        evidence = {"original": describe(baseline, {})}
        parent = (feedback.get("last") or {}).get("evaluate") or {}
        if parent.get("status") == "success":
            evidence["parent"] = describe(parent, original)
        recent = next((r for r in reversed(feedback.get("history") or [])
                       if (r.get("evaluate") or {}).get("status") == "success"), None)
        if recent and recent["evaluate"] != parent:
            evidence["latest_measured_trial"] = dict(idea=recent.get("strategy_id"),
                                                      **describe(recent["evaluate"], original))
        feedback["mapped_evidence"] = evidence
        instruction = (
            "Use the measured critical path and mapped cell area below to choose ONE localized change. "
            "For a measured parent, weigh the area and delay regressions against the original. "
            "State which signal or datapath you change and why in the JSON strategy field. "
            "Gate instance numbers describe a mapped path; infer the RTL cone from its ports and operators. "
            "Preserve unrelated arithmetic, reset, flags, control priority and declarations literally. "
            "During repair change only the cause of the observed mismatch.\n"
        )
        return strategy, label, instruction + json.dumps(evidence, separators=(",", ":")) + "\n" + prompt


def select(history, baseline, feedback):
    prior = history[-1] if history else {}
    measured = [r for r in history if r.get("equivalent") and score(r, feedback["baseline"]) is not None]
    best = max(measured, key=lambda r: rank_key(r, feedback["baseline"]), default=None)
    route, parent = "explore", baseline
    if (prior.get("verify", {}).get("error_type") == "not_equivalent"
            and "counterexample" in str(prior["verify"].get("error_log", "")).lower()
            and not any(r.get("route") == "repair" for r in history)):
        route, parent = "repair", prior
    elif best and prior.get("route") != "refine" and (
        acceptable(best, feedback["baseline"]) or best is prior
    ):
        route, parent = "refine", best
    feedback.update(route=route, last=None if parent is baseline else parent,
                    temperature=0.6 if route == "explore" else 0.3)
    return parent


def annotate(row, history, baseline, feedback):
    v35_engine.annotate(row, history, baseline, feedback)
    row["mapped_evidence"] = feedback.get("mapped_evidence")


def stop_search(history, baseline):
    wins = [(i, score(r, baseline)) for i, r in enumerate(history) if acceptable(r, baseline)]
    if not wins:
        return False
    index, best = max(wins, key=lambda pair: pair[1])
    return best >= 2 and len(history) - 1 - index >= 2
