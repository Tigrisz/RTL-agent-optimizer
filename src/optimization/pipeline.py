"""Speculative parallel-sum rewrites for sliced pipelined unsigned adders."""
import re

from .analyzer import strip_comments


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


def generate(src, p, *, serial=False, narrow=None):
    chains = p.get("valid_chains", [])
    if len(chains) != 1 or p["cells"].get("$add",0) < 2:
        return
    enable, valid, stages = chains[0]
    ports = p["ports"]
    data = [n for n,v in ports.items() if v["width"] > 1 and v["direction"] == "input"]
    outs = [n for n,v in ports.items() if v["width"] > 1 and v["direction"] == "output"]
    header = strip_comments(src).split(";",1)[0]
    edges = set(re.findall(r"posedge\s+(\w+)\s*(?:,|or)\s*negedge\s+(\w+)",strip_comments(src)))
    if len(data)!=2 or len(outs)!=1 or len(edges)!=1 or len(ports)!=7 or "input" not in header:
        return
    clk, rst = next(iter(edges))
    a,b = data
    out = outs[0]
    w = ports[a]["width"]
    if not (w == ports[b]["width"] == ports[out]["width"]-1 and w >= 8):
        return
    width = re.search(r"\[([^\[\]:]+):\s*0\s*\]\s*" + re.escape(a) + r"\b", header)
    if not width:
        return
    # Start near the source slice size so short controller runs see
    # low-depth candidates before aggressively widening the adder.
    choices = (stages,) if serial else dict.fromkeys((stages+1, stages, 8, 3, 2, 1, 4, 5))
    for parts in choices:
        if parts > w or parts > (stages if serial else 2**(stages-1)):
            continue
        # Add one bit to each ordinary partition. The narrower one absorbs
        # the width difference without dropping or repeating any input bits.
        if narrow is not None and (not 0 <= narrow < parts or w//parts < parts):
            continue

        def bound(j):
            offset = 0 if narrow is None else (j if j <= narrow else j-parts)
            suffix = f"{offset:+d}" if offset else ""
            return f"(W3*{j}/{parts}{suffix})"

        lines = [header+";", f"localparam W3 = ({width[1]})+1;", f"reg [{stages-2}:0] vp;"]
        reset = ["vp <= 0;", f"{valid} <= 0;"]
        update = [f"vp <= (vp << 1) | {enable};", f"{valid} <= vp[{stages-2}];"]
        # Each entry stores a local sum including carry. Merge adjacent
        # entries by incrementing the upper sum with the lower carry.
        level = []
        for j in range(parts):
            lo, hi = bound(j), bound(j+1)
            sl = f"[{hi}-1:{lo}]"
            level.append((lo,hi,f"{{1'b0,{a}{sl}}} + {{1'b0,{b}{sl}}}"))
        for i in range(stages):
            regs = []
            for j,(lo,hi,expr) in enumerate(level):
                q = f"sum_{i}_{j}"
                lines.append(f"reg [{hi}-{lo}:0] {q};")
                reset.append(f"{q} <= 0;")
                gate = f"if (vp[{stages-2}]) " if i == stages-1 else ""
                update.append(f"{gate}{q} <= {expr};")
                regs.append((lo,hi,q))
            level = []
            # Serial merging corrects each upper slice only once. Remaining
            # partial sums move forward until their carry is available.
            merge_end = min(2, len(regs)) if serial else len(regs)
            for j in range(0, merge_end, 2):
                if j+1 == len(regs):
                    level.append(regs[j])
                    continue
                lo,mid,x = regs[j]
                _,hi,y = regs[j+1]
                level.append((lo,hi,f"{{({y} + {x}[{mid}-{lo}]), {x}[{mid}-{lo}-1:0]}}"))
            if serial:
                level.extend(regs[2:])
        lines += [f"assign {out} = {regs[0][2]};", f"always @(posedge {clk} or negedge {rst}) begin",
                  f"  if (!{rst}) begin", *("    "+v for v in reset), "  end else begin",
                  *("    "+v for v in update), "  end", "end", "endmodule"]
        yield f"sum-tree-{parts}", f"Parallel sum tree, {parts} partitions, {stages} registers", "\n".join(lines)
