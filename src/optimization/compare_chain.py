"""Rewrite chains of zero-extended strict unsigned comparisons locally."""
import re

CMP = re.compile(r"assign\s+(\w+)\s*=\s*\(\((\d+)'\(\$unsigned\((\w+)\)\)\)\s*<\s*\((\w+)\)\)\s*;")


def variants(src, modes, masks):
    hits = list(CMP.finditer(src))
    if len(hits) < 2:
        return
    for mode in modes:
        for mask in masks:
            code = src
            for i,m in reversed(list(enumerate(hits))):
                if not mask & (1<<i):
                    continue
                q,n,b,x = m.groups()
                w = int(n)-1
                if w < 2:
                    continue
                lo = f"{x}[{w-1}:0]"
                if mode == "borrow":
                    expr = f"({x} >= {b}) && ({x} != {b})"
                elif mode == "msb":
                    expr = f"{x}[{w}] | ({lo} > {b})"
                elif mode == "invert":
                    expr = f"!({x} <= {b})"
                elif mode == "offset":
                    expr = f"{x} >= ({{1'b0,{b}}} + 1'b1)"
                elif mode.startswith("split"):
                    k = max(1, min(w-1, w//2 + int(mode[5:] or 0)))
                    a, y = f"{x}[{w-1}:{k}]", f"{b}[{w-1}:{k}]"
                    expr = f"{x}[{w}] | ({a}>{y}) | (({a}=={y}) & ({x}[{k-1}:0]>{b}[{k-1}:0]))"
                elif mode == "complement":
                    expr = f"(~{lo} < ~{b}) | {x}[{w}]"
                else:
                    raise ValueError(mode)
                code = code[:m.start()] + f"assign {q} = {expr};" + code[m.end():]
            yield f"cmp-{mode}-{mask:x}", "Partition strict comparison chain", code
