import collections, json, re, shutil, subprocess, tempfile
from pathlib import Path

def strip_comments(s):
    return re.sub(r'//[^\n]*|/\*[\s\S]*?\*/', ' ', s)

def quoted(p):
    return '"' + str(p).replace('\\','/').replace('"','\\"') + '"'

def analyze(path, top=None, yosys='yosys', enrich=None):
    s=strip_comments(Path(path).read_text(encoding='utf-8'))
    modules=re.findall(r'\bmodule\s+(\w+)',s)
    # Only infer for a single-module file; callers supply top otherwise.
    top=top or (modules[0] if len(modules)==1 else None)
    patterns={'add':r'(?<!\+)\+(?!\+)', 'sub':r'(?<!-)-(?!-)', 'mul':r'(?<!\()\*', 'shift':r'<<|>>', 'compare':r'==|!=|>=|<=|(?<![<>])[<>](?![<>])', 'mux':r'\?|\b(?:case|if)\b', 'register':r'\b(?:posedge|negedge)\b', 'memory':r'\]\s*\w+\s*\[', 'logic':r'[&|^]'}
    counts={k:len(re.findall(v,s)) for k,v in patterns.items()}
    tags={k for k,v in counts.items() if v}
    if tags & {'add','sub','mul'}: tags.add('arithmetic')
    profile={'top':top,'modules':modules,'tags':sorted(tags),'source_counts':counts,'netlist_status':'unavailable','cells':{},'ports':None,'parameters':None}
    if not shutil.which(yosys) or not top or not re.fullmatch(r'[A-Za-z_][\w$]*',top): return profile
    try:
        with tempfile.TemporaryDirectory() as td:
            dest=Path(td)/'n.json'; script=f'read_verilog -sv {quoted(Path(path).resolve())}; hierarchy -check -top {top}; proc; flatten; opt; check -assert; write_json {quoted(dest)}'
            p=subprocess.run([yosys,'-Q','-T','-p',script],capture_output=True,text=True,timeout=45)
            if p.returncode: profile.update(netlist_status='error',error=p.stderr[-1000:] or p.stdout[-1000:]); return profile
            m=json.loads(dest.read_text())['modules'][top]; cells=m.get('cells',{}); hist=collections.Counter(c['type'] for c in cells.values())
            if enrich: profile.update(enrich(m))
            profile.update(netlist_status='success',cells=dict(hist),ports={k:{'direction':v['direction'],'width':len(v['bits']),'signed':v.get('signed',0),'offset':v.get('offset',0),'upto':v.get('upto',0)} for k,v in m['ports'].items()},port_order=list(m['ports']),parameters=m.get('parameter_default_values',{}),wide_cells=sorted([{'name':k,'type':c['type'],'widths':{n:len(bits) for n,bits in c.get('connections',{}).items()}} for k,c in cells.items()],key=lambda c:max(c['widths'].values(),default=0),reverse=True)[:12])
            for kind,types in {'add':('$add',),'sub':('$sub',),'compare':('$gt','$ge','$lt','$le','$eq'),'mux':('$mux','$pmux'),'shift':('$shl','$shr','$sshl','$sshr'),'register':('$dff','$adff','$sdff','$dffe'),'memory':('$mem',)}.items():
                if any(any(t.startswith(x) for x in types) for t in hist): tags.add(kind)
            profile['tags']=sorted(tags)
    except (OSError,ValueError,KeyError,subprocess.TimeoutExpired) as e: profile.update(netlist_status='error',error=str(e)[:1000])
    return profile
