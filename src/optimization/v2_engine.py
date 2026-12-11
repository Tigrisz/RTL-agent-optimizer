from pathlib import Path
import hashlib,json,os,re,time,uuid,math
from .analyzer import analyze,strip_comments
from .rule_rewriter import generate as rules_generate
from .llm_client import generate as llm_generate,LLMError,load_env
RULES=json.loads(Path(__file__).with_name('rules.json').read_text())

def digest(s): return hashlib.sha256(re.sub(r'\s+','',strip_comments(s)).encode()).hexdigest()
def result(status,**kw): return dict(status=status,candidate_path=None,strategy=None,error_type=None,error_log=None,**{}) | kw

def build_prompt(source,profile,rule,feedback,mode):
    recent=feedback.get('history',[])[-8:]
    compact=[{k:r.get(k) for k in ('strategy_id','status','gain','equivalent','area','delay','timing_met','error_type')} for r in recent]
    last=feedback.get('last') or {}; ver=last.get('verify') or {}; ev=last.get('evaluate') or {}
    info={'baseline':feedback.get('baseline'),'last_verify':{k:ver.get(k) for k in ('status','equivalent','error_type')},'error_excerpt':str(ver.get('error_log') or ev.get('error_log') or '')[-1600:],'last_evaluate':{k:ev.get(k) for k in ('status','area','delay','timing_met')},'history':compact,'delay_limit':feedback.get('delay_limit')}
    return f'''Optimize synthesized hardware area while satisfying delay constraint. Mode: {mode}.
Preserve all top-level ports (order, names, widths, signedness), parameters/defaults, exact arithmetic and undefined behavior, reset/clock/enable, every observable cycle, handshake and latency. Never modify tests, evaluation scripts, constraints or golden RTL; no undocumented assumptions, blackboxes, synthesis-only tricks or simulation tasks. Do not infer functionality from module names. Use self-contained synthesizable Verilog/SystemVerilog.
Circuit profile: {json.dumps(profile,ensure_ascii=False)}
Primary expert strategy: {rule[0]} {rule[1]}: {rule[3]}
Alternative directions: {feedback.get('direction','area-first; explore distinct architecture')}
Evaluation feedback: {json.dumps(info,ensure_ascii=False,default=str)}
If repair, correct specific failure without changing contract. If timing repair, target serial dependency and fanout; do not add latency. Avoid previously unsuccessful strategy unless correcting a specific reason. Return JSON object with keys strategy, semantic_risks, rtl (complete source). No markdown.
RTL:\n{source}'''

class Optimizer:
    def __init__(self,outdir='runs/d_candidates',yosys='yosys',client=llm_generate,enable_llm=True):
        self.outdir=Path(outdir).resolve(); self.yosys=yosys; self.client=client; self.enable_llm=enable_llm
        self.seen=set(); self.attempts={}; self.analysis_cache={}
    def profile(self,path,top):
        key=(str(Path(path).resolve()),hashlib.sha256(Path(path).read_bytes()).hexdigest(),top)
        if key not in self.analysis_cache: self.analysis_cache[key]=analyze(path,top,self.yosys,getattr(self,"enrich",None))
        return self.analysis_cache[key]
    def _legacy_plan(self,fb,history,p,scope,parent,src,mode):
        def priority(r):
            matches=len(set(r[2]) & set(p['tags'])); rec=[h for h in history if h.get('strategy_id')==r[0]]; measured=[h['gain'] for h in rec if isinstance(h.get('gain'),(float,int))]; learned=sum(measured)/len(measured) if measured else 0
            return 2*matches+2*learned-.8*self.attempts.get((scope,parent,r[0]),0)-.3*sum(h.get('equivalent') is False for h in rec)
        ranked=sorted(RULES,key=priority,reverse=True)
        rule=ranked[0]; rid=rule[0]; self.attempts[(scope,parent,rid)]=self.attempts.get((scope,parent,rid),0)+1
        if fb.get('variant')=='fixed': rule=['fixed','generic',[],'Improve area and delay without changing functionality.']; rid='fixed'
        prompt=build_prompt(src,p,rule,fb,mode) if fb.get('variant')!='fixed' else 'Return JSON with complete equivalent rtl, optimize synthesized area without increasing delay, preserve ports and cycles. RTL:\n'+src
        return rule, prompt

    plan = None
    transforms = None
    def optimize(self,current_rtl,feedback=None):
        fb=feedback or {}; start=time.monotonic(); usage={}; rid=None; provider_model=None
        try:
            path=Path(current_rtl).resolve(); src=path.read_text(encoding='utf-8'); top=fb.get('top'); p=self.profile(path,top); top=p['top']; scope=str(fb.get('run_id') or fb.get('golden_rtl') or path); parent=digest(src)
            if p['netlist_status']=='error': return result('error',error_type='parent_analysis_error',error_log=p.get('error'))
            self.seen.add((scope,parent)); history=fb.get('history',[]); last=fb.get('last') or {}; ver=last.get('verify') or {}; ev=last.get('evaluate') or {}
            mode='refine' if history else 'explore'
            if ev.get('timing_met') is False: mode='timing_repair'
            if ver.get('equivalent') is False: mode='repair'
            options=[] if self.plan or fb.get('variant')=='fixed' or mode=='repair' else list(rules_generate(src))
            if self.transforms and mode != "repair": options = self.transforms(src,p,fb)
            candidate=None; strategy=None; source='rule'
            for rule_id,name,code in options:
                if (scope,digest(code)) not in self.seen: rid,strategy,candidate=rule_id,name,code; break
            if candidate is None:
                if not self.enable_llm: return result('failed',error_type='no_rule_candidate',error_log='No unused deterministic transform.')
                if self.plan:
                    rid, label, prompt = self.plan(src,p,fb)
                    rule = [rid,label]
                else:
                    rule, prompt = self._legacy_plan(fb,history,p,scope,parent,src,mode)
                    rid = rule[0]
                obj,usage=self.client(prompt,max_tokens=int(fb.get('max_output_tokens',4096)),temperature=float(fb.get('temperature',.5)))
                candidate=obj['rtl'].strip(); strategy=str(obj.get('strategy') or rule[1])[:300]; source='llm'
                provider_model = obj.get('provider_model')
            h=digest(candidate)
            meta=dict(strategy=strategy,strategy_id=rid,source=source,parent_hash=parent,candidate_hash=h,usage=usage,generation_time=round(time.monotonic()-start,3),verification_status='not_run')
            if provider_model: meta['provider_model'] = provider_model
            if (scope,h) in self.seen: return result('failed',error_type='duplicate',error_log='Repeated RTL',**meta)
            self.seen.add((scope,h))
            # Reject non-synthesizable / external dependencies; Yosys and B are final gates.
            if not re.search(r'\bmodule\b',candidate) or re.search(r'`include\b|\$(?:system|fopen|readmem[hb]|finish|stop|display)\b|\b(?:blackbox|whitebox)\b',strip_comments(candidate),re.I): return result('failed',error_type='unsafe_or_incomplete_rtl',**meta)
            folder=self.outdir/uuid.uuid4().hex; folder.mkdir(parents=True); dest=folder/'candidate.v'; dest.write_text(candidate+'\n',encoding='utf-8')
            cp=self.profile(dest,top)
            if cp['netlist_status']=='error': return result('failed',error_type='syntax_or_elaboration',error_log=cp.get('error'),**meta)
            if p['ports'] is not None and (p['ports']!=cp['ports'] or p.get('port_order')!=cp.get('port_order') or p['parameters']!=cp['parameters']): return result('failed',error_type='interface_mismatch',**meta)
            out=result('success',candidate_path=str(dest),precheck=cp['netlist_status'],candidate_id=folder.name,**meta); (folder/'generation.json').write_text(json.dumps(out,indent=2,ensure_ascii=False)); return out
        except LLMError as e: return result('timeout' if e.kind=='api_timeout' else 'error',strategy_id=rid,error_type=e.kind,error_log=str(e),usage=getattr(e,'usage',usage),generation_time=round(time.monotonic()-start,3))
        except (OSError,ValueError,KeyError,TypeError) as e: return result('error',error_type='generation_error',error_log=str(e),usage=usage,strategy_id=rid)
    def optimize_batch(self,current_rtl,feedback=None,max_candidates=3): return [self.optimize(current_rtl,feedback) for _ in range(max_candidates)]

_default=None
def optimize(current_rtl,feedback=None):
    global _default
    if _default is None:
        load_env(os.getenv('D_ENV_FILE','.env.d'), prefer_key=True)
        _default=Optimizer(os.getenv('D_OUTDIR','runs/d_candidates'),os.getenv('YOSYS_BIN','yosys'))
    return _default.optimize(current_rtl,feedback)
def optimize_batch(current_rtl,feedback=None,max_candidates=3): return [optimize(current_rtl,feedback) for _ in range(max_candidates)]
