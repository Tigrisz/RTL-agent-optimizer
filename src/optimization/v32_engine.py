"""D 3.2: prioritize circuit-specific rewrites and use measured parents."""
from . import v31_engine, v32_rules


class Optimizer(v31_engine.Optimizer):
    def transforms(self, src, p, feedback):
        if feedback.get("route", "explore") == "explore":
            yield from v32_rules.generate(src, p)
        for tag, label, candidate in super().transforms(src, p, feedback):
            if tag.startswith("serial-narrow"):
                for block in (2, 4):
                    yield from v32_rules.emit(
                        f"{tag}-block{block}", label+" with short local adders",
                        candidate, v32_rules.block_partial_sums(candidate, block),
                    )
            yield tag, label, candidate

    def plan(self, src, p, feedback):
        strategy, label, prompt = super().plan(src, p, feedback)
        rules = [tag for tag, _, _ in v32_rules.generate(src, p)]
        if rules:
            prompt = ("Focused task: pursue a materially different implementation from these "
                      f"applicable RTL rewrites: {', '.join(rules)}. "
                      "Use the measured area and depth of previous candidates to choose a change.\n" + prompt)
        return strategy, label, prompt


def select(history, baseline, feedback):
    if len(history) < 8 and (history or not feedback.get("seed")):
        feedback.update(route="explore", last=None, temperature=0.55)
        return baseline
    return v31_engine.select(history, baseline, feedback)


annotate = v31_engine.annotate
