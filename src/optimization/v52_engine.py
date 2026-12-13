"""V5.2. Pick architecture-specific prompts from verified area and timing feedback."""
from . import v35_prompts, v51_engine as prior

score = prior.score
rank_key = prior.rank_key
acceptable = prior.acceptable
annotate = prior.annotate
logic_depth_limit = False


def instruction(family, name):
    return dict(v35_prompts.STRATEGIES[family])[name]


FIELDS = (
    "Use continuous wires. In dependency order define sign equality first, unsigned low field "
    "aliases second, then their modular difference, modular sum and selected field (difference "
    "for equal signs, sum otherwise). After that define a strict unsigned first-greater flag, "
    "then zero detection on the selected field. Choose the opposite-sign result sign by a "
    "mux controlled by that strict flag: true selects the FIRST sign, false selects the SECOND "
    "sign (including ties). Use nested selects: equal signs always "
    "pass the first sign even for negative zero; otherwise zero clears the sign, else use "
    "the sign mux. Concatenate final sign and selected field. No always block."
)
PIPELINE = (
    "Compress only upper operand delay chains. For each upper slice compute the unsigned sum "
    "of the two explicitly zero-extended inputs at edge one. Keep the extra bit at EVERY "
    "delay register. For slice k (one-based) retain exactly k-1 such registers in sequence, "
    "shifting unconditionally on every edge. At its original enabled edge k add only the old "
    "preceding carry to the LAST delayed extended sum. Never skip a delay or re-add a carry. "
    "Leave all result slices, their alignment registers, output concatenation, first slice, "
    "valid and reset behavior verbatim. Check adjacent valid inputs with different carries."
)
ACCUMULATE = (
    instruction("batch-accumulator", "segmented-accumulator") +
    " Keep all original counter, valid and ready blocks intact. Implement the datapath as "
    "continuous wires AFTER the sequential blocks: alias each nibble of the input and visible "
    "sum, explicitly zero extend to five bits for both additions including carry-in. Derive "
    "both top bits from the OLD visible output and high carry. Use no extra registers. "
    "Concatenate the two new high bits and two result nibbles into ONE next-word wire, "
    "then use ONE whole-word assignment in the accumulation branch, never partial writes."
)

# Each entry names the performance dimension, then describes an alternative for the model.
# No circuit IDs, RTL fragments, reference outputs or archived candidates enter the search.
IDEAS = {
    "signed-magnitude": (
        ("timing", "parallel-zero", FIELDS + " Move only the zero detector to the truncated SUM "
         "directly, independent of the field mux; it affects only the opposite-sign branch."),
        ("area", "borrow-order", FIELDS + " Implement strict order via no borrow of a widened "
         "unsigned subtraction AND unequal magnitudes. Use its low field for the difference."),
        ("timing", "two-slice-magnitude", instruction("signed-magnitude", "two-slice-magnitude")),
        ("area", "conditional-invert", "Use a single modular add/sub with conditional second "
         "operand inversion and carry-in. Maintain a parallel strict order comparator. " + prior.CHECKS["signed-magnitude"]),
    ),
    "batch-accumulator": (
        ("timing", "segmented-accumulator", instruction("batch-accumulator", "segmented-accumulator")),
        ("timing", "parallel-carry", "Retain exact advance and terminal logic. Keep only the visible "
         "accumulator. Compute the low half carry and both possible upper half sums in parallel; "
         "select by low carry. Preserve extra unsigned bits; use one final first-load mux."),
        ("area", "phase-fold", "Delete only redundant state. Use natural wrapping count, derive "
         "next valid from advance and old all-ones count. Compute input-width sum plus carry "
         "and increment the two high output bits by carry. First load clears those two bits."),
        ("timing", "carry-groups", "Use short three-bit groups and a final truncated group. Compute "
         "carry into each group from lower original operand bits by unsigned comparison against "
         "the same-width complemented second operand. Keep a single first-load mux after the sum."),
    ),
    "pipelined-sum": (
        ("area", "compact-operand-pipeline", instruction("pipelined-sum", "compact-operand-pipeline") +
         " Explicitly zero extend both operands. Count each delay chain before emitting."),
        ("timing", "last-lanes", "Apply the following compression only to the last two slices. "
         "Keep earlier slices verbatim. " + PIPELINE),
        ("area", "last-lane", "Apply this only to the final slice with the longest delay. " + PIPELINE),
    ),
    "stack": (
        ("area", "live-banks", "Keep the pointer, exact blocking order and all output and flag "
         "updates. Remove only writes that clear unused storage on reset and after a pop: a "
         "slot is rewritten before it is next read. Retain X and FULL hold on reset."),
        ("timing", "split-stack-read", instruction("stack", "split-stack-read")),
    ),
    "unrolled-compare-subtract": (
        ("timing", "split-prefix", "Keep original remainder and quotient wiring verbatim. In only "
         "the last half of the comparison stages use extra MSB OR high group greater OR (high "
         "equal AND low two bits strictly greater). Do not alter any subtract or mux."),
        ("area", "sparse-prefix", "Keep all operations verbatim except alternate strict compares "
         "counted backward starting at the last. Factor those as extra MSB OR high greater OR "
         "(high equal AND low three bits strictly greater)."),
        ("timing", "shared-compare", instruction("unrolled-compare-subtract", "shared-compare")),
    ),
    "shift": (
        ("area", "factor-shift", instruction("shift", "factor-shift")),
        ("timing", "early-low", "First mux the input vector by the low shift bit. Apply one-hot "
         "masks decoded from the remaining bits for constant even shift amounts. Balance the OR tree."),
    ),
    "iterative-arithmetic": (
        ("area", "divider-phase", instruction("iterative-arithmetic", "divider-phase")),
        ("timing", "prefix-only", "Only rewrite final conditional negations. Bit zero passes and "
         "higher bits XOR the live sign predicate AND a prefix OR of lower bits. Keep all state."),
    ),
    "round": (
        ("area", "group-increment", instruction("round", "group-increment")),
        ("timing", "speculate-round", instruction("round", "speculate-round")),
    ),
}


def initial_idea(family, source):
    if family == "signed-magnitude":
        return "ordered-fields", FIELDS
    if family == "batch-accumulator":
        return "whole-word-carry", ACCUMULATE
    if family == "pipelined-sum":
        return "aligned-prefix-sums", PIPELINE
    return prior.structural_proposal(family, source)


def focus(history, base):
    """Compare weighted deficits of the best measured equivalent, including negative trials."""
    measured = [r for r in history if r.get("equivalent") is True
                and (r.get("evaluate") or {}).get("status") == "success"
                and score(r, base) is not None]
    best = max(measured, key=lambda r: rank_key(r, base), default=None)
    if not best:
        return None
    area = 50 * (best["area"] / base["area"] - 1)
    delay = 30 * (best["real_delay_ns"] / base["real_delay_ns"] - 1)
    return "timing" if delay > area else "area"


def next_idea(family, features, history, base):
    used = {r.get("strategy_id") for r in history}
    target = focus(history, base)
    options = [item for item in IDEAS.get(family, ()) if item[1] not in used]
    if options:
        _, name, advice = next((item for item in options if item[0] == target), options[0])
        return name, advice
    for feature in features:
        if feature not in used:
            return feature, prior.OPPORTUNITIES[feature]
    return prior.exploration(family, features, history, base)


class Optimizer(prior.Optimizer):
    initial_idea = staticmethod(initial_idea)
    next_idea = staticmethod(next_idea)


def select(history, baseline, feedback):
    # Reserve a single witness-guided repair for exhausted structural alternatives.
    last = history[-1] if history else {}
    family = last.get("family")
    tried = {r.get("strategy_id") for r in history}
    check = last.get("verify") or {}
    if (len(history) >= 3 and "repair" not in tried
            and all(name in tried for _, name, _ in IDEAS.get(family, ()))
            and not prior.best_trial(history, feedback["baseline"])
            and last.get("candidate_path") and last.get("equivalent") is False
            and check.get("error_type") == "not_equivalent"
            and "counterexample" in str(check.get("error_log")).lower()):
        feedback.update(route="repair", last=last, temperature=0.25)
        return last
    feedback.update(route="explore", last=None, temperature=0.45 if len(history) < 2 else 0.68)
    return baseline


def stop_search(history, baseline):
    best = prior.best_trial(history, baseline)
    if not best:
        return False
    gain = score(best, baseline)
    if gain >= 8 or (gain >= 2.8 and len(history) >= 2):
        return True
    family = best.get("family")
    done = {r.get("strategy_id") for r in history}
    return ((family in IDEAS and all(name in done for _, name, _ in IDEAS[family]))
            or prior.stop_search(history, baseline))
