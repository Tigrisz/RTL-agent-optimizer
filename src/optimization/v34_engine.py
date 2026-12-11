"""V3.4 searches across architectures against mapped delay instead of an LTP cap."""

from . import v33_engine, v34_rules

score = v33_engine.score
rank_key = v33_engine.rank_key
annotate = v33_engine.annotate
logic_depth_limit = False

PRIORITY = {
    "shift-decode-02-1": -25, "shift-decode-12-0": -24, "shift-012": -23,
    "shift-decode-12-1": -22,
    "round-group4": -25, "round-group3-factored": -24, "round-group6": -23,
    "round-group4-factored": -22,
    "magnitude-carry-lookahead-2": -25, "magnitude-carry-lookahead-2-zerotest": -24,
    "magnitude-carry-lookahead-2-diff3": -23, "magnitude-carry-lookahead-6-zerotest": -22,
    "division-grouped-2-1-ff": -25, "division-grouped-4-2-55": -24,
    "division-grouped-2-3-55": -23, "cmp-split-1-fc": -22,
    "acc-split-4-0": -25, "acc-split-5-0": -24, "acc-explicit-wrap-sticky-high": -23,
    "lifo-read-0-0": -25, "lifo-onehot-select": -24, "lifo-read-1-0": -23, "lifo-read-0-1": -22,
    "serial-local-3-5": -25, "serial-local-3-3": -24, "serial-narrow-1-block2": -23,
    "radix-positive-divisor-4-neg": -25, "radix-positive-divisor-5-neg": -24,
    "radix-phase-narrow-neg-prefix-6": -23, "radix-phase-narrow": -22,
}


def acceptable(row, baseline):
    if (row.get("equivalent") is not True or row.get("timing_met") is False
            or row.get("evaluate", {}).get("status") != "success"):
        return False
    value = score(row, baseline)
    return value is not None and value > 1e-7


class Optimizer(v33_engine.Optimizer):
    def transforms(self, src, profile, feedback):
        if feedback.get("route") in {"refine-measured", "repair"}:
            return
        previous = list(super().transforms(src, profile, feedback))
        if feedback.get("route", "explore") != "explore":
            yield from previous
            return
        candidates = [*v34_rules.generate(src, profile), *previous]
        depth_limited = feedback.get("delay_limit") is not None and feedback.get("delay_unit") != "ns"

        def priority(item):
            tag = item[0]
            if depth_limited and tag.startswith("shift-decode-"):
                return 1
            return PRIORITY.get(tag, 0)

        yield from sorted(candidates, key=priority)

    def plan(self, src, profile, feedback):
        strategy, label, prompt = super().plan(src, profile, feedback)
        if feedback.get("delay_limit") is None:
            prompt = prompt.replace(", target depth <= None", "")
        evaluated = [r for r in feedback.get("history", [])
                     if r.get("real_delay_ns") is not None]
        facts = "; ".join(
            f'{r.get("strategy_id")}: area={r["area"]:.3f}, delay={r["real_delay_ns"]:.5f} ns'
            for r in evaluated[-6:]
        )
        focus = (
            "Improve the measured parent with a materially different datapath. "
            "Try an architecture change that reduces gate dependencies, shared control fanout, "
            "or registers while retaining the exact observable RTL behavior. "
            f"Measured candidates: {facts}. Logic-level count is diagnostic unless explicitly constrained.\n"
        )
        return strategy, label, focus + prompt


def model_tried(history):
    return any(row.get("source") == "llm" or row.get("usage") for row in history)


def select(history, baseline, feedback):
    if feedback.get("seed") and not history:
        feedback.update(route="inherit", last=None, temperature=0.5)
        return baseline
    base = feedback["baseline"]
    viable = [row for row in history if acceptable(row, base)]
    best = max(viable, key=lambda row: rank_key(row, base), default=baseline)
    if len(history) == 4 and not model_tried(history) and (score(best, base) or 0) < 2:
        feedback.update(route="refine-measured", last=best if best is not baseline else None, temperature=0.65)
        return best
    feedback.update(route="explore", last=None, temperature=0.55)
    return baseline


def stop_search(history, baseline):
    scores = [score(row, baseline) for row in history if acceptable(row, baseline)]
    best = max(scores, default=0.0)
    if (len(history) >= 3 and best >= 8) or (len(history) >= 4 and best >= 2):
        return True
    return len(history) >= 6 and best > 0 and model_tried(history)
