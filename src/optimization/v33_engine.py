"""V3.3 measured area/timing selection and bounded optimization effort."""
from . import v32_engine


def ppa_proxy(area, delay_ns, baseline_area, baseline_ns):
    """Weighted relative improvement used locally. This is not a rank score."""
    if None in (area, delay_ns, baseline_area, baseline_ns) or not baseline_area or not baseline_ns:
        return None
    return 50 * (1 - area / baseline_area) + 30 * (1 - delay_ns / baseline_ns)


def score(row, base):
    return ppa_proxy(row.get("area"), row.get("real_delay_ns"),
                     base.get("area"), base.get("real_delay_ns"))


def acceptable(row, base):
    if not (row.get("equivalent") is True and row.get("timing_met") is True
            and row.get("evaluate", {}).get("status") == "success"):
        return False
    value = score(row, base)
    return value is not None and value > 1e-7


def rank_key(row, base):
    return score(row, base), row["area"] < base["area"], -row["real_delay_ns"], -row["area"]


class Optimizer(v32_engine.Optimizer):
    def transforms(self, src, profile, feedback):
        from .v33_rules import reorder_transforms

        yield from reorder_transforms(src, profile, super().transforms(src, profile, feedback))

    def plan(self, src, profile, feedback):
        strategy, label, prompt = super().plan(src, profile, feedback)
        baseline = feedback.get("baseline") or {}
        recent = [f'{row.get("strategy_id")}={row["real_delay_ns"]:.5f} ns'
                  for row in feedback.get("history", []) if row.get("real_delay_ns") is not None]
        focus = ("Minimize the combination of area and mapped OpenSTA delay. "
                 f"Original delay: {baseline.get('real_delay_ns')} ns. "
                 "Previous measured delays: " + ", ".join(recent[-6:]) + ". "
                 "Reduce the longest data path and preserve the cycle contract. "
                 "Try a different structure from candidates whose timing got worse.\n")
        return strategy, label, focus + prompt


def select(history, baseline, feedback):
    if history and (history[-1].get("source") == "llm" or
                    history[-1].get("error_type") == "output_format"):
        from . import v31_engine
        return v31_engine.select(history, baseline, feedback)
    return v32_engine.select(history, baseline, feedback)


def stop_search(history, baseline):
    """Stop after credible improvement and a bounded search for alternatives."""
    best = max((score(row, baseline) for row in history if acceptable(row, baseline)),
               default=0.0)
    if best >= 8 and len(history) >= 2:
        return True
    if best >= 2 and len(history) >= 4:
        return True
    # A smaller gain gets more comparisons, but only one extra model call.
    model_attempts = sum(row.get("source") == "llm" or bool(row.get("usage"))
                         for row in history)
    return best > 0 and len(history) >= 5 and model_attempts >= 1


annotate = v32_engine.annotate
