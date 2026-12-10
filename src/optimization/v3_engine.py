"""Structure-driven D optimizer. No benchmark names or precomputed RTL."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import re

from .analyzer import strip_comments
from . import pipeline
from .v2_engine import Optimizer as Base


def graph_features(module):
    """Walk data dependencies between registers, ignoring internal net names."""
    cells = module["cells"]
    names = {tuple(v["bits"]): k for k, v in module["netnames"].items()
             if not v.get("hide_name")}
    regs, widths, drivers = [], Counter(), {}
    for name, cell in cells.items():
        kind, pins = cell["type"], cell["connections"]
        if "ff" in kind and "Q" in pins:
            q = tuple(pins["Q"])
            regs.append((len(q), names.get(q, "?"), names.get(tuple(pins["D"]), "logic")))
        for port, bits in pins.items():
            if cell["port_directions"][port] == "output":
                widths[f"{kind}:{len(bits)}"] += 1
                for bit in bits:
                    if isinstance(bit, int):
                        drivers[bit] = name
    paths = {}
    def chain(key, active):
        if key in paths:
            return paths[key]
        if key in active or len(active) >= 100:
            return ()
        c = cells[key]
        if "ff" in c["type"] or "mem" in c["type"]:
            return ()
        parents = {drivers[b] for p, bits in c["connections"].items()
                   if c["port_directions"][p] == "input" for b in bits if b in drivers}
        prefix = max((chain(k, active | {key}) for k in sorted(parents)), key=len, default=())
        paths[key] = prefix + (c["type"],)
        return paths[key]
    longest = max((chain(k, set()) for k in cells), key=len, default=())
    return dict(valid_chains=pipeline.valid_chains(module), register_bits=sum(x[0] for x in regs), wide_registers=sorted(regs, reverse=True)[:16],
                operator_widths=dict(widths.most_common(18)), operator_chain=longest[:24],
                direct_register_links=sum(d in {r[1] for r in regs} and d != "?" for _, _, d in regs))


def report_features(row):
    report = Path(row.get("report_path") or ".")
    if not report.is_file():
        return {}
    log = report.read_text(errors="replace")
    seq = re.search(r"used for sequential elements:\s*[\d.]+ \(([\d.]+)%", log)
    path = log.split("Longest topological path")[-1].split("\n\n")[0]
    nodes = re.findall(r"^\s*\d+:\s+([^\n]+?)(?: \(via .*)?$", path, re.M)
    hist = re.findall(r"^\s*(\d+)\s+[\d.E+-]+\s+(\w+_X\d+)\s*$", log, re.M)
    return dict(sequential_area_pct=float(seq[1]) if seq else 0,
                path_ends=[s[:80] for s in nodes[:1]+nodes[-1:]],
                mapped_mix=sorted((name, int(n)) for n, name in hist))


def directions(p):
    h = p["cells"]
    add, sub = h.get("$add", 0), h.get("$sub", 0)
    choices = []
    if p.get("direct_register_links", 0) >= 3 and add >= 2:
        choices += [
            ("early-sum", "Replace operand delay banks by one full precision sum on ingress, hold that sum on disabled input, then shift results EVERY cycle alongside valid. Keep exact bubble outputs and reset. Use one wide +."),
            ("split-sum", "Compute low and high half sums concurrently at ingress, register partial sums only, inject low carry next cycle. Align lower bits and valid through remaining stages. Hold last accepted inputs' results across bubbles."),
            ("precompute", "All slices compute local extended a+b at ingress. Delay compact partial sums, never both operands. Propagate carries one stage at a time by conditional increments. Preserve disabled behavior."),
            ("retime", "Repartition into unequal low/high slices so later stage has shorter carry path. Shift a compact result, move enables to the last output register if equivalent.")]
    if sub >= 3 and max(h.get("$lt",0), h.get("$gt",0)) >= 3:
        choices += [
            ("local-slice", "Keep the unrolled structure and casts intact. Optimize ONLY the final compare/subtract pair by comparing high and low chunks in parallel. Keep strict ties and high quotient bits. Eliminate trivial renames."),
            ("parallel-compare", "Keep comparison parallel to subtraction. Factor strict x>y as high-bit OR low comparison where legal. Truncate subtraction to retained bits. Keep ties, initial step and zero divisor exact."),
            ("hybrid", "Alternate independent compare/sub stages with shared-borrow stages. Preserve strict > via widened x+~y carry, correct difference by +1. Optimize total depth, avoid chaining every carry."),
            ("lookahead", "Split each strict magnitude compare into independent high and low chunks, parallel to narrow difference. Mux retained bits. Exploit known leading zeros."),
            ("borrow", "Share subtract and decision using extended difference, borrow and nonzero. Preserve strict ties, truncations, zero behavior. Use compact generate loop."),
            ("speculate", "Precompute both paths for a pair of iterations and select late to shorten serial chain; use only on bottleneck stages.")]
    if any("mem" in t for t in h) or ("memory" in p["tags"] and p.get("register_bits") and not p.get("valid_chains")):
        choices += [("control-min", "Keep memory, blocking assignment order and storage addressing identical. Flatten ONLY redundant complementary else-if branches and implicit holds. Preserve all arithmetic and flag expressions exactly, including bit selects. Never initialize a flag the original reset leaves unchanged."), ("stack", "Consider shift-register storage replacing decoded addresses. Track occupancy compactly. Keep pre-update read, flag reset/hold and don't-care behavior."),
                    ("encoded", "Redesign pointer in one-hot or thermometer form, derive flags from occupancy, avoid clearing unobservable dead entries if proven overwritten before read.")]
    if p.get("register_bits") and not p.get("valid_chains"):
        choices += [
            ("state-fold", "Merge redundant states, exploit counter wrap and derive terminal event combinationally. Keep exact reset and transaction priority, including idle output."),
            ("operand-gate", "Move load/clear multiplexers before arithmetic. Mask the old operand at group start, use a single adder, factor enables. Preserve unusual valid behavior literally."),
            ("state-code", "Change state encoding radically. Store only observable bits, fold busy/valid into phase where legal. Exploit unreachable states after reset."),
            ("sign-fold", "Factor conditional negation into XOR mask and shared carry. Keep live vs sampled signs, widths, handshake, and final partial writes exact.")]
    if add and sub and not p.get("register_bits"):
        choices += [("parallel-alu", "Separate sign logic and magnitude datapath. Use continuous assigns only. Compute both modular sum and difference in parallel, select magnitude via ternary, then test SELECTED magnitude (never raw sum) for zero in a separate wire. Select preliminary sign independently by ternary, mask it as the last step. For unlike signs take sign from strict larger magnitude (second on tie), suppress only wrapped zero sign. Preserve same-sign subtraction literally when applicable."), ("shared-alu", "One modular add/sub via replicated XOR mask and carry-in. Derive independent sign using original strict comparison and wrapped-zero detection; do not reinterpret signed format."),
                    ("zero-test", "Factor sign predicates. Compute zero of modular sum in parallel using operand identities, preserve underflow and equal magnitude tie behavior.")]
    if not add and not sub and not p.get("register_bits"):
        choices += [("shift", "Infer single variable logical shift where possible; collapse mux hierarchy into one vector expression."),
                    ("reorder", "Permute independent mux stages; handle low control bit FIRST, then highest, then remaining. Explicit constant fill.")]
    return choices + [
        ("decode", "Minimize control truth table with boolean factoring, preserve explicit don't-cares. Share common decode terms and zero tests."),
        ("carry", "Rebuild arithmetic with grouped propagate/generate or split conditional increment. Balance reductions; shorten the critical chain."),
        ("factor", "Push selections to narrower operands, share arithmetic, factor complementary conditions and exploit width bounds."),
        ("radical", "Invent a fundamentally different architecture. Change internal data representation and algebra, not signal names. Optimize mapped cell area.")]


class Optimizer(Base):
    enrich = staticmethod(graph_features)

    def transforms(self, src, p, fb):
        if fb.get('route', 'explore') == 'explore':
            yield from pipeline.generate(src, p)

    def plan(self, src, p, fb):
        history = fb.get("history") or []
        last = fb.get("last") or {}
        ev = last.get("evaluate") or fb.get("baseline") or {}
        used = Counter(x.get("strategy_id") for x in history)
        options = directions(p)
        key = fb.get("run_id", "")
        strategy, hint = min(options, key=lambda x: max(used[x[0]], self.attempts.get((key,x[0]),0)))
        self.attempts[key,strategy] = self.attempts.get((key,strategy),0) + 1
        features = {k:p[k] for k in ("valid_chains","register_bits","wide_registers","operator_widths","operator_chain","direct_register_links") if k in p}
        hardware = report_features(ev)
        hardware["mapped_mix"] = sorted(hardware.get("mapped_mix", []),key=lambda x:-x[1])[:6]
        recent = [[r.get(k) for k in ("strategy_id","area","delay","equivalent","error_type","same_mapping")] for r in history[-10:]]
        verify = last.get("verify") or {}
        mode = fb.get("route","explore")
        if mode == "depth":
            hint = "Keep the area breakthrough, break serial dependencies, parallelize decisions and arithmetic. " + hint
        if mode == "repair":
            hint = "Repair this failed candidate against the original. " + str(verify.get("error_log") or "")[-600:] + hint
            src += "\nREFERENCE RTL:\n" + (fb.get("reference_rtl") or Path(fb["golden_rtl"]).read_text())
        prompt = f"""Redesign the RTL aggressively for minimum Nangate45 area. Route {mode}. {hint}
Exact port names/order/types/widths, parameters, cycle behavior including idle outputs, latency, reset, truncation, strict comparisons and X cases. No test assumptions. Synthesizable self-contained SystemVerilog. No external files, directives or simulation tricks.
Yosys structural facts (register rows bits,Q,D): {json.dumps(features)}
Mapped parent: area {ev.get('area')}, depth {ev.get('delay')}, target depth <= {fb.get('delay_limit')}; {json.dumps(hardware)}
Trials [idea,area,depth,equivalent,error,same mapped mix and metrics]: {json.dumps(recent)}
Avoid repeating mapped structures. Return JSON with strategy (short) and rtl (complete source, compact, no markdown).
RTL:
{strip_comments(src)}"""
        return strategy, hint, prompt



def fingerprint(ev):
    mix = report_features(ev).get("mapped_mix")
    if mix:
        return hashlib.sha256(json.dumps([ev["area"], ev["delay"], mix]).encode()).hexdigest()
    return None


def annotate(row, history, base, fb):
    sig = fingerprint(row.get("evaluate") or {})
    prior = {x.get("mapping") for x in history} | {fingerprint(fb["baseline"])}
    row.update(route=fb["route"], mapping=sig, same_mapping=bool(sig and sig in prior))


def select(history, base, fb):
    i = len(history)
    pool = [x for x in history if x.get("area") and not x.get("same_mapping")]
    feasible = [x for x in pool if x["timing_met"] and x["area"] < base["area"]]
    deep = [x for x in pool if not x["timing_met"] and x["area"] < base["area"]]
    last = history[-1] if history else {}
    route, parent = "explore", base
    if i >= 3 and i % 5 != 0:
        if deep and i % 3 == 0:
            route, parent = "depth", min(deep, key=lambda x:x["area"])
        elif last.get("equivalent") is False and last.get("candidate_path") and i % 4 == 3:
            route, parent = "repair", last
        elif feasible and i % 2:
            route, parent = "refine", min(feasible, key=lambda x:x["area"])
        elif pool and i % 4 == 2:
            route, parent = "speed", min(pool, key=lambda x:x["delay"])
    fb.update(last=parent if parent is not base else None, route=route,
              temperature=0.85 if route == "explore" else 0.42)
    return parent
