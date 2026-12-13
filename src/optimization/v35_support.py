"""Netlist features, verification evidence and ranking for model-only search."""

from collections import Counter
from pathlib import Path
import hashlib
import json
import re


def valid_chains(module):
    ports = module["ports"]
    inputs = {tuple(p["bits"]): k for k,p in ports.items() if p["direction"] == "input"}
    links = {}
    for cell in module["cells"].values():
        if cell["type"] not in ("$dff", "$adff", "$sdff"):
            continue
        pins = cell["connections"]
        links[tuple(pins["Q"])] = tuple(pins["D"])
    chains = []
    for k, p in ports.items():
        if p["direction"] != "output" or len(p["bits"]) != 1:
            continue
        bits, seen = tuple(p["bits"]), set()
        while bits in links and bits not in seen:
            seen.add(bits)
            bits = links[bits]
        if bits in inputs and len(seen) >= 2:
            chains.append((inputs[bits], k, len(seen)))
    return chains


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
    return dict(valid_chains=valid_chains(module), register_bits=sum(x[0] for x in regs), wide_registers=sorted(regs, reverse=True)[:16],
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


def fingerprint(ev):
    mix = report_features(ev).get("mapped_mix")
    if mix:
        return hashlib.sha256(json.dumps([ev["area"], ev["delay"], mix]).encode()).hexdigest()
    return None


def annotate(row, history, base, fb):
    sig = fingerprint(row.get("evaluate") or {})
    prior = {x.get("mapping") for x in history} | {fingerprint(fb["baseline"])}
    row.update(route=fb["route"], mapping=sig, same_mapping=bool(sig and sig in prior))


def diagnosis(verify):
    err = verify.get("error_log") or ""
    values = dict(re.findall(r"\b((?:in|gold|gate)_\w+)=(-?\d+)\(", err))
    mismatches = []
    for k,v in values.items():
        if k.startswith("gold_") and "gate_"+k[5:] in values:
            diff = int(v) ^ int(values["gate_"+k[5:]])
            if diff:
                mismatches.append((k[5:], hex(diff) if diff > 0 else "sign mismatch"))
    return {"failures": mismatches, "inputs": {k:v for k,v in values.items() if k.startswith("in_")},
            "trace": err[:480]}


def ppa_proxy(area, delay_ns, baseline_area, baseline_ns):
    """Weighted relative improvement used locally. This is not a rank score."""
    if None in (area, delay_ns, baseline_area, baseline_ns) or not baseline_area or not baseline_ns:
        return None
    return 50 * (1 - area / baseline_area) + 30 * (1 - delay_ns / baseline_ns)


def score(row, base):
    return ppa_proxy(row.get("area"), row.get("real_delay_ns"),
                     base.get("area"), base.get("real_delay_ns"))


def rank_key(row, base):
    return score(row, base), row["area"] < base["area"], -row["real_delay_ns"], -row["area"]


def acceptable(row, baseline):
    if (row.get("source") != "llm" or row.get("equivalent") is not True
            or row.get("timing_met") is False
            or row.get("evaluate", {}).get("status") != "success"):
        return False
    value = score(row, baseline)
    return value is not None and value > 1e-7


def token_count(u):
    if isinstance(u.get('total_tokens'),int): return u['total_tokens']
    if isinstance(u.get('prompt_tokens'),int) and isinstance(u.get('completion_tokens'),int): return u['prompt_tokens']+u['completion_tokens']
    return None
