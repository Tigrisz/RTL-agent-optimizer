"""V5.4: guide compact storage, check carries and retire unproductive retries."""
import re

from . import v51_engine, v52_engine, v53_engine as prev
from .v35_support import token_count

score = prev.score
rank_key = prev.rank_key
acceptable = prev.acceptable
annotate = prev.annotate
logic_depth_limit = False

STACK = "stack"
STACK_PLANS = ("depth-banks", "address-banks", "reset-live-banks")
ACC_PLANS = ("checked-phase", "word-merge", "byte-carry")
MEMORY = re.compile(r"\breg\s*\[\s*\d+\s*:\s*0\s*\]\s*(\w+)\s*\[\s*0\s*:\s*(\d+)\s*\]")


def stack_depth(source):
    """Recognize a small descending stack with an empty sentinel one past the last word."""
    match = MEMORY.search(source)
    if not match:
        return None
    memory, high = match.groups()
    size = int(high) + 1
    if size not in (2, 4, 8):
        return None
    for ptr in re.findall(rf"\b{memory}\s*\[\s*(\w+)\s*\]", source):
        one = r"(?:\d+\s*'[bd])?1\s*;"
        if (re.search(rf"\b{ptr}\s*=\s*(?:\d+\s*'d)?{size}\s*;", source)
                and all(re.search(rf"\b{ptr}\s*=\s*{ptr}\s*{op}\s*{one}", source)
                        for op in (r"\+", "-"))):
            return size
    return None


def supports(family, profile, source):
    if family == STACK:
        return stack_depth(source) is not None
    return prev.matches(family, profile, source)


def depth_advice(n):
    return (
        f"Use {n} separate unreset word registers and a {n+1}-bit one-hot occupancy. "
        f"Bit 0 means empty, bit {n} means full. To preserve the original zero pointer "
        f"meaning full, invert ONLY the full bit for storage: decoded depth = stored state "
        f"XOR binary {1 << n:0{n+1}b}. Enabled reset stores binary {(1 << n) + 1:0{n+1}b}, "
        "sets EMPTY, leaves FULL untouched. No initialization. Use old DECODED depth for "
        "every test. FULL and EMPTY are write-only outputs: never read them for control. "
        f"Push requires enable, no reset, write and decoded bit {n} clear. Pop requires "
        "enable, no reset, read and decoded bit 0 clear. Use nonblocking updates. "
        "On push shift decoded depth left one and XOR the same constant AFTER shifting. "
        f"Set FULL from old depth bit {n-1} and clear EMPTY. On pop shift right one, "
        "re-encode, clear FULL and set EMPTY from old bit 1. On blocked enabled operations "
        f"set FULL from old bit {n} and EMPTY from bit 0. Disabled holds all. "
        "Use one posedge block per bank j writing on push AND depth bit j only. Read via OR "
        "of masked words: bank j is selected by depth bit j+1. No arrays. One enabled "
        "clocked block handles state and flags. In a separate enabled clocked block, "
        "output zero on reset, else old read word on pop, else explicit width-wide X. "
        "Check reset, first push, last push, attempted overflow and pop from full."
    )


ADDRESS = (
    "Keep the original binary pointer and exact blocking statement order. Change only "
    "storage. Replace the array with individually named registers. At push use a case "
    "on the low bits of the ALREADY decremented pointer for fixed writes. At pop use "
    "a case on the low bits BEFORE increment to read the bank. Eliminate reset clears "
    "of the words and pop clearing as each dead slot is rewritten before any read. "
    "Keep all original FULL and EMPTY assignments including FULL hold on reset, retain X."
)

PHASE = (
    "Use two clocked blocks with original asynchronous reset. Keep original advance "
    "condition even on invalid input. First block explicitly wraps the two-bit count at "
    "three on advance, and assigns valid on EVERY cycle to advance AND old count three. "
    "Second block stores only the visible accumulator. Use two unsigned five-bit adders. "
    "Add the two zero-extended low nibbles. Add the two zero-extended high nibbles and "
    "the low carry. Byte carry is bit 4 of the high sum. Form a separate EIGHT-bit "
    "low byte from the lower FOUR bits of each sum. No nine-bit intermediate. "
    "On advance and old count zero load the input with both high bits clear. Otherwise "
    "on advance use three non-overlapping assignments: low byte gets the eight bits, "
    "bit 8 toggles on byte carry, bit 9 gets old bit 9 OR (old bit 8 AND byte carry). "
    "Never concatenate carry into the low byte. Check four samples of 255 give "
    "255,510,765,1020. Hold the entire sum on stall, deassert valid."
)


def propose(family, source, history, base):
    used = {r.get("strategy_id") for r in history}
    if family == STACK:
        if STACK_PLANS[0] not in used:
            return STACK_PLANS[0], depth_advice(stack_depth(source))
        if STACK_PLANS[1] not in used:
            return STACK_PLANS[1], ADDRESS
        return STACK_PLANS[2], v52_engine.instruction(STACK, "stack-live-storage")
    if family == prev.ACC:
        if ACC_PLANS[0] not in used:
            return ACC_PLANS[0], PHASE
        if ACC_PLANS[1] not in used:
            return ACC_PLANS[1], v52_engine.ACCUMULATE + (
                " Retain the original block order. Put arithmetic wires after the last "
                "block. Check that adding 1 to 255 gives 256. Preserve both overflow bits.")
        return ACC_PLANS[2], (
            "Keep original control and use one 9-bit unsigned add of the old low byte "
            "and input. Separately increment the top two bits by that addition's carry. "
            "Load on first advance. Keep one whole-word write and no duplicate accumulator.")
    if family == prev.CHAIN and history:
        return "tail-retry", v51_engine.structural_proposal(family, source)[1] + (
            " Use one local function for the comparison only. Keep the exact wiring.")
    return prev.idea(family, source, history, base)


class Optimizer(prev.Optimizer):
    supports = staticmethod(supports)
    propose = staticmethod(propose)


def select(history, baseline, feedback):
    if history and history[-1].get("strategy_id") in STACK_PLANS + ACC_PLANS:
        feedback.update(route="explore", last=None, temperature=0.32)
        return baseline
    return prev.select(history, baseline, feedback)


def stop_search(history, baseline):
    if not history:
        return False
    last = history[-1]
    name = last.get("strategy_id")
    best = v51_engine.best_trial(history, baseline)
    gain = score(best, baseline) if best else 0
    if name in ("tail-window", "tail-retry"):
        return best is not None or len(history) >= 2
    if name == "ordered-fields" and gain >= 3:
        return True
    if name in STACK_PLANS and last.get("family") == STACK:
        return gain >= 3 or (best is not None and len(history) >= 2) or len(history) >= 3
    if name in ACC_PLANS:
        spent = sum(token_count(row.get("usage") or {}) or 0 for row in history)
        return gain >= 1.5 or (best is not None and len(history) >= 2) or spent >= 4800 or len(history) >= 3
    return prev.stop_search(history, baseline)
