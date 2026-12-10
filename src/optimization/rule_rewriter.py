"""Narrow source transformations. All candidates still require independent B verification."""
import re
from .analyzer import strip_comments

def generate(source):
    # Exact duplicate ternary branches are a safe four-state identity for ordinary expressions;
    # limit to identifiers to avoid side effects. Work on comment-free source.
    s=strip_comments(source)
    pat=r'\b([A-Za-z_]\w*)\s*\?\s*([A-Za-z_]\w*)\s*:\s*\2\b'
    out,n=re.subn(pat,r'\2',s)
    if n: yield 'R11','identical mux branch elimination',out
    # Conditional incrementer: explicitly unsigned simple wire declarations, equal widths,
    # a one-bit input. X propagation may differ; independent verification is mandatory.
    widths={m.group(2):int(m.group(1))+1 for m in re.finditer(r'\b(?:wire|input|output)\s+(?:wire\s+)?\[(\d+)\s*:\s*0\]\s*(\w+)\s*(?=[;,\)])',s)}
    single=set(re.findall(r'\b(?:wire|input)\s+(?:wire\s+)?(\w+)\s*(?=[;,\)])',s))
    for m in re.finditer(r'\bassign\s+(\w+)\s*=\s*(\w+)\s*\+\s*(\w+)\s*;',s):
        y,a,b=m.groups(); w=widths.get(y,0)
        if w<2 or w!=widths.get(a) or b not in single: continue
        for group in (2,4,8):
            if group>=w: continue
            lines=[]
            for lo in range(0,w,group):
                hi=min(w,lo+group)-1; cin=b if lo==0 else f'({b} & (&{a}[{lo-1}:0]))'
                lines.append(f'assign {y}[{hi}:{lo}] = {a}[{hi}:{lo}] + {cin};')
            yield 'R09',f'conditional increment group {group}',s[:m.start()]+ '\n'.join(lines)+s[m.end():]
