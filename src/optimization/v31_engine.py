"""D 3.1. Inherited designs enter the same validation path as fresh proposals."""
from pathlib import Path
import hashlib
import json
import re

from . import compare_chain, pipeline, v3_engine


def seeds(checks, revision, case_id):
    pool = {}
    for folder in checks:
        evidence = json.loads((folder / "recheck.json").read_text())
        if evidence["source_commit"] != revision:
            raise ValueError("Seed revision does not match golden source")
        for row in evidence["results"]:
            if row["case"] != case_id:
                continue
            for item in row["attempts"]:
                if not item["accepted"]:
                    continue
                path = (folder / item["rtl"]).resolve()
                if not path.is_relative_to(folder.resolve()):
                    raise ValueError("Unexpected seed location")
                data = path.read_bytes()
                sha = hashlib.sha256(data).hexdigest()
                if sha != item["rtl_sha256"]:
                    raise ValueError("Seed digest mismatch")
                ev = item["evaluate"]
                pool[sha] = (ev["area"], ev["delay"], str(path), data.decode())
    return sorted(pool.values())


def free_internal_data(code):
    """Only the valid chain and final holding register need asynchronous reset."""
    stage = max(map(int, re.findall(r"reg .*? sum_(\d+)_\d+;", code)))
    head, sep, body = code.partition("always @")
    clk = re.search(r"posedge (\w+)", body)[1]
    kept, data = [], []
    for line in body.splitlines():
        reg = re.match(r"    sum_(\d+)_\d+ <= (.*);", line)
        if reg and int(reg[1]) < stage:
            if reg[2] != "0":
                data.append(line)
        else:
            kept.append(line)
    return head + f"always @(posedge {clk}) begin\n" + "\n".join(data) + "\nend\n" + sep + "\n".join(kept)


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


class Optimizer(v3_engine.Optimizer):
    def transforms(self, src, p, fb):
        if fb.get("route") == "inherit":
            _,_,path,rtl = fb["seed"]
            yield "archive", path, rtl
            return
        if fb.get("route", "explore") != "explore":
            return
        chains = p.get("valid_chains", [])
        if len(chains) == 1:
            stages = chains[0][2]
            for narrow in dict.fromkeys((1, stages-2, None, 0)):
                for _, _, code in pipeline.generate(src, p, serial=True, narrow=narrow):
                    label = "uniform" if narrow is None else f"narrow-{narrow}"
                    yield f"serial-{label}", "Correct one slice per stage", free_internal_data(code)
        for tag, label, code in pipeline.generate(src,p):
            yield tag+"-valid", label+"; reset control/output only", free_internal_data(code)
        count = len(compare_chain.CMP.findall(src))
        if count >= 2:
            full = (1<<count)-1
            alternate = sum(1<<k for k in range(1,count,2))
            tail = full ^ ((1 << max(1,count//4))-1)
            groups = full ^ sum(1<<k for k in range(0,count,4))
            # A leading-bit decision at the final stage can shorten the
            # output mux path while preceding comparisons use chunked logic.
            if count >= 3:
                last = next(compare_chain.variants(src, ["msb"], [1 << (count-1)]))
                mixed = next(compare_chain.variants(last[2], ["split-2"], [tail]))
                yield "cmp-final-msb", "Mixed split/leading-bit comparisons", mixed[2]
            for mode, mask in [("split-1",tail), ("split-2",groups), ("split",alternate),
                               ("split1",tail), ("split-2",full), ("borrow",full), ("split",full)]:
                yield from compare_chain.variants(src, [mode], [mask])
        yield from super().transforms(src,p,fb)

    def plan(self, src, p, fb):
        strategy, label, prompt = super().plan(src, p, fb)
        if fb.get("route") == "repair":
            failure = diagnosis(fb["last"]["verify"])
            prompt = ("Debug this exact counterexample. Ignore unrelated architecture suggestions. "
                      "Fix the first divergent signal, trace its carry, enable and cycle. Do not special-case inputs. "
                      + json.dumps(failure) + "\n" + prompt)
            strategy = "repair-"+strategy
        return strategy, label, prompt


def select(history, base, fb):
    seed = fb.get("seed")
    if seed and not history:
        fb.update(route="inherit",last=None)
        return base
    prior = history[-1] if history else {}
    err = prior.get("verify",{})
    if (err.get("error_type") == "not_equivalent" and prior.get("candidate_path")
            and prior.get("route") != "repair" and sum(r["route"]=="repair" for r in history)<2):
        fb.update(route="repair",last=prior,temperature=.2)
        return prior
    if len(history)==2 and history[0].get("strategy_id")=="archive" and history[0].get("timing_met"):
        fb.update(route="refine",last=history[0],temperature=.42)
        return history[0]
    return v3_engine.select(history,base,fb)


def annotate(row, history, base, fb):
    v3_engine.annotate(row,history,base,fb)
    if row.get("strategy_id") == "archive":
        row["source"] = "archive"
    if row.get("verify",{}).get("error_type") == "not_equivalent":
        row["diagnosis"] = diagnosis(row["verify"])
