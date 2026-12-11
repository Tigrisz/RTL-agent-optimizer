"""Independent D experiment; not a replacement for team B/C sign-off."""
import argparse, concurrent.futures, csv, hashlib, json, math, os, re, shutil, subprocess, sys, time, uuid
from pathlib import Path
from .v2_engine import Optimizer
from .analyzer import quoted
from .llm_client import load_env
from src.evaluation.sta import METHOD, measure as measure_sta, timing_ports
TOPS=['barrel_shifter','fp_rounding','fixed_point_subtractor','div_16bit','verified_accu','LIFObuffer','verified_adder_64bit','verified_radix2_div']
MODES={'fast':(9,2,2),'balanced':(24,3,3),'max':(60,5,4)}

def dump(p,obj): Path(p).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def run(cmd,log,timeout=300,cwd=None,env=None):
    try:
        p=subprocess.run(cmd,capture_output=True,text=True,errors='replace',timeout=timeout,cwd=cwd,env=env); text=p.stdout+'\n'+p.stderr; rc=p.returncode
    except subprocess.TimeoutExpired as e: text='TIMEOUT\n'+str(e.stdout or '')+'\n'+str(e.stderr or ''); rc=None
    except OSError as e: text=str(e); rc=-1
    Path(log).write_text(text,encoding='utf-8'); return rc,text

def evaluate(rtl,top,folder,args,limit=None):
    folder.mkdir(parents=True,exist_ok=True); n=folder/'mapped.json'; log=folder/'synth.log'
    read=f'read_verilog -sv {quoted(rtl)}; hierarchy -check -top {top}; '
    mapped = folder / 'mapped.v'
    if args.liberty:
        lib=quoted(args.liberty)
        script=f'{read} synth -top {top} -flatten; ltp -noff; design -reset; {read} read_liberty -lib {lib}; synth -top {top} -flatten -noabc; dfflibmap -liberty {lib}; abc -liberty {lib}; stat -liberty {lib}; write_json {quoted(n)}; write_verilog -noattr -noexpr -simple-lhs {quoted(mapped)}'
    else: script=f'{read} synth -top {top} -flatten; stat; ltp -noff; write_json {quoted(n)}'
    rc,text=run([args.yosys,'-Q','-T','-p',script],log,args.timeout)
    out={'status':'timeout' if rc is None else 'error','area':None,'delay':None,'timing_met':None,'area_unit':'liberty_area' if args.liberty else 'generic_cell_count','delay_unit':'generic_logic_levels','error_type':'synthesis_error','error_log':text[-1200:],'report_path':str(log)}
    if rc!=0: return out
    try:
        cells=json.loads(n.read_text())['modules'][top]['cells']; area=float(len(cells)); dep=re.findall(r'\(length=(\d+)\)',text)
        if args.liberty:
            m=re.findall(r'Chip area for module\s+[^:]+:\s*([0-9.eE+-]+)',text)
            if not m or re.search(r'Area for cell type .* is unknown',text,re.I): raise ValueError('missing or incomplete mapped area')
            area=float(m[-1])
        if not dep or not math.isfinite(area) or area<=0: raise ValueError('missing valid metrics')
        depth=int(dep[-1]); out.update(status='success',area=area,delay=depth,timing_met=None if limit is None else depth<=limit,error_type=None,error_log=None,cell_count=len(cells))
    except (OSError,KeyError,ValueError,TypeError) as e: out.update(error_type='metric_parse_error',error_log=str(e))
    if out["status"] == "success":
        if args.liberty:
            try:
                clock, reset = timing_ports(Path(rtl).read_text(encoding="utf-8"), {})
                out.update(measure_sta(mapped, args.liberty, top, clock, reset, folder / "timing.sta.log"))
            except ValueError as exc:
                out.update(real_delay_ns=None, real_delay_status="unsupported", real_delay_error=str(exc))
        else:
            out.update(real_delay_ns=None, real_delay_status="liberty_unavailable", real_delay_method=METHOD)
    return out

def verify(gold,candidate,top,folder,args,case):
    folder.mkdir(parents=True,exist_ok=True); tb=args.demo_root/'case'/'tb'/f'case{case}_tb.v'; log=folder/'verify_stdout.log'
    cmd=[sys.executable,str(args.demo_root/'equiv_agent.py'),'--gold',str(gold),'--opt',str(candidate),'--top',top,'--outdir',str(folder),'--no-llm']
    if tb.is_file(): cmd+=['--tb-file',str(tb)]
    env=os.environ.copy(); env['YOSYS_BIN']=str(shutil.which(args.yosys) or args.yosys)
    rc,text=run(cmd,log,args.timeout,cwd=args.demo_root,env=env)
    out=dict(status='success' if rc==0 else 'failed' if rc==2 else 'timeout' if rc is None else 'error',equivalent=True if rc==0 else False if rc==2 else None,error_type=None if rc==0 else 'not_equivalent' if rc==2 else 'verification_timeout' if rc is None else 'verification_error',error_log=None if rc==0 else text[-1500:],method='official_vcd_simulation',formal_proof=False,log_path=str(log))
    if rc==0 and args.formal:
        # Formal attempt independent of simulation; no proof on failure/timeout.
        f=folder/'formal.log'; script=f'read_verilog -sv {quoted(gold)}; hierarchy -check -top {top}; proc; flatten; memory; opt; rename {top} gold; design -stash gold_design; read_verilog -sv {quoted(candidate)}; hierarchy -check -top {top}; proc; flatten; memory; opt; rename {top} gate; design -stash gate_design; design -copy-from gold_design gold; design -copy-from gate_design gate; equiv_make gold gate equiv; hierarchy -top equiv; equiv_simple; equiv_induct -seq 8; equiv_status -assert'
        frc,ft=run([args.yosys,'-Q','-T','-p',script],f,args.timeout); out.update(formal_proof=frc==0,formal_log=str(f),method='simulation_and_yosys_equiv_attempt',formal_status='proven_by_yosys_equiv' if frc==0 else 'inconclusive')
        # Yosys equiv_induct is conditional on initial synchronization; do not label full reset-aware proof.
        if frc!=0: out.update(status='error',equivalent=None,error_type='formal_inconclusive',error_log=ft[-1000:])
    return out

def gain(base,ev):
    if ev.get('status')!='success': return None
    return .5*(1-ev['area']/base['area'])+.3*((base['delay']-ev['delay'])/max(1,base['delay']))
def pareto(rows):
    return [r for r in rows if not any(q['area']<=r['area'] and q['delay']<=r['delay'] and (q['area']<r['area'] or q['delay']<r['delay']) for q in rows)]
def token_count(u):
    if isinstance(u.get('total_tokens'),int): return u['total_tokens']
    if isinstance(u.get('prompt_tokens'),int) and isinstance(u.get('completion_tokens'),int): return u['prompt_tokens']+u['completion_tokens']
    return None

def experiment(case,args,root,planner=None):
    start=time.monotonic(); top=TOPS[case-1]; gold=(args.demo_root/'case'/f'case{case}'/'rtl.v').resolve(); folder=root/f'case{case}'; folder.mkdir(); initial_sha=sha(gold)
    base=evaluate(gold,top,folder/'baseline',args); dump(folder/'baseline.json',base)
    if base['status']!='success': return dict(case=case,top=top,status='baseline_error',error=base['error_log'])
    limit=args.max_depth
    if limit is None and getattr(planner, 'logic_depth_limit', True):
        limit=base['delay']
    base['timing_met']=None if limit is None else base['delay']<=limit; dump(folder/'baseline.json',base)
    baseline_check=verify(gold,gold,top,folder/'baseline'/'self_check',args,case); dump(folder/'baseline_verify.json',baseline_check)
    if baseline_check['status']!='success': return dict(case=case,top=top,status='baseline_verification_error',error=baseline_check['error_log'])
    cap,width,stall=MODES[args.mode]; cap=args.max_candidates or cap; cap=1 if args.variant=='fixed' else cap
    opt=(planner.Optimizer if planner else Optimizer)(folder/'generated',args.yosys,enable_llm=not args.rules_only); history=[]; nodes=[]; tokens=0; unknown_usage=0; best_gain=0.; no_improve=0; last=None
    base_node={'candidate_path':str(gold),'area':base['area'],'delay':base['delay'],'gain':0.,'timing_met':base['timing_met'],'candidate_id':'baseline'}
    prepare_start = getattr(args, "prepare_start", None)
    start_rtl = gold
    if prepare_start:
        start_rtl = prepare_start(gold, top, args.yosys, folder)
        if start_rtl != gold:
            variant_check = verify(gold,start_rtl,top,folder/"start_check",args,case)
            dump(folder/"start_verification.json",variant_check)
            if not (variant_check["status"] == "success" and variant_check["equivalent"] is True):
                return dict(case=case,top=top,status="start_verification_error",baseline_area=base["area"])
            base_node["candidate_path"] = str(start_rtl)
    for i in range(cap):
        if tokens>=args.token_budget or time.monotonic()-start>=args.case_seconds: break
        frontier=pareto(nodes+[base_node]); ranked=sorted(frontier,key=lambda r:(r['timing_met'] is True,r['gain']),reverse=True)
        # Retain original and diverse non-dominated parents; periodically explore from golden.
        parent=base_node if i<min(3,cap) or i%4==0 else ranked[(i-3)%min(width,len(ranked))]
        remaining=max(1,args.token_budget-tokens); fb={'run_id':str(folder),'golden_rtl':str(gold),'top':top,'history':history,'last':last,'baseline':base,'delay_limit':limit,'variant':args.variant,'max_output_tokens':min(args.max_output_tokens,remaining),'temperature':.5 if i%3 else .8,'direction':['minimize area by sharing','reduce critical path','seek alternative arithmetic or state architecture'][i%3]}
        # Only use failure repair when failed RTL is available and syntax-valid enough for analysis.
        if last and last.get('verify',{}).get('equivalent') is False and last.get('candidate_path') and i%3==1: parent={'candidate_path':last['candidate_path']}
        elif last and last.get('candidate_path')!=parent['candidate_path']:
            fb['last']=next((h for h in reversed(history) if h.get('candidate_path')==parent['candidate_path']),None)
        if planner:
            fb["seed"] = getattr(args, "seed", None)
            parent = planner.select(history, base_node, fb)
        g=opt.optimize(parent['candidate_path'],fb); rec=dict(g,iteration=i+1,parent_path=parent['candidate_path']); u=g.get('usage') or {}; n=token_count(u)
        if n is not None: tokens+=n
        elif g.get('source')=='llm' or g.get('error_type','') in ('api_timeout','api_error','api_http_error','output_format'): unknown_usage+=1
        rec.update(equivalent=None,area=None,delay=None,gain=None,timing_met=None,
                   real_delay_ns=None, real_delay_status='not_evaluated'); old_best=best_gain
        if g['status']=='success':
            c=Path(g['candidate_path']); d=c.parent; v=verify(gold,c,top,d/'verification',args,case); rec['verify']=v; rec['equivalent']=v['equivalent']
            if v['status']=='success' and v['equivalent'] is True:
                ev=evaluate(c,top,d/'evaluation',args,limit); rec['evaluate']=ev; rec.update(area=ev['area'],delay=ev['delay'],timing_met=ev['timing_met'],gain=gain(base,ev))
                rec.update(real_delay_ns=ev.get("real_delay_ns"),
                           real_delay_status=ev.get("real_delay_status", "not_evaluated"))
                if rec['gain'] is not None:
                    nodes.append(rec)
                    if rec['timing_met'] and rec['gain']>best_gain: best_gain=rec['gain']
        if planner:
            planner.annotate(rec, history, base_node, fb)
        if planner and getattr(planner, "score", None) is not None:
            rec["ppa_proxy"] = planner.score(rec, base)
        history.append(rec); last=rec
        with (folder/'candidates.jsonl').open('a',encoding='utf-8') as f: f.write(json.dumps(rec,ensure_ascii=False,allow_nan=False)+'\n')
        print(f"case{case} iter{i+1}: {rec['status']} {rec.get('strategy_id')} gain={rec['gain']}",flush=True)
        no_improve=0 if best_gain>old_best else no_improve+1
        if g.get('error_type') in ('missing_api_config','no_rule_candidate'): break
        if unknown_usage: break # fail closed on unknown accounting
        if planner and getattr(planner, "stop_search", None) and planner.stop_search(history, base): break
        if not planner and i>=3 and no_improve>=stall*width: break
    feasible=[r for r in nodes if r['timing_met'] is True and r['gain']>0]; best=max(feasible,key=lambda r:r['gain']) if feasible else base_node
    if planner:
        if getattr(planner, "rank_key", None):
            best = max((r for r in nodes if planner.acceptable(r, base)),
                       key=lambda r: planner.rank_key(r, base), default=base_node)
        else:
            best = min([base_node]+[r for r in nodes if r['timing_met'] and r['area'] < base['area']], key=lambda r:(r['area'],r['delay']))
        feasible = best is not base_node
    shutil.copyfile(gold if best is base_node else best['candidate_path'],folder/'best.v'); assert sha(gold)==initial_sha,'golden changed during run'
    dump(folder/'pareto.json',pareto(nodes+[base_node])); report={'case':case,'top':top,'status':'positive_gain' if feasible else 'no_positive_gain','golden':str(gold),'golden_sha256':initial_sha,'baseline_area':base['area'],'baseline_delay':base['delay'],'area':best['area'],'delay':best['delay'],'area_gain':1-best['area']/base['area'],'delay_gain':(base['delay']-best['delay'])/max(1,base['delay']),'gain':best['gain'],'timing_met':best['timing_met'],'delay_limit':limit,'delay_constraint':'logic_depth_proxy_only','area_unit':base['area_unit'],'delay_unit':base['delay_unit'],'verification_method':'official_vcd_simulation'+(' + conditional Yosys equiv attempt' if args.formal else ''),'team_signoff':False,'best_candidate':best['candidate_id'],'tokens_reported':tokens,'unknown_usage_calls':unknown_usage,'runtime_seconds':round(time.monotonic()-start,3),'attempts':len(history),'variant':args.variant}; report.update(start_rtl=str(start_rtl),start_rtl_sha256=sha(start_rtl),
         baseline_real_delay_ns=base.get("real_delay_ns"),
         real_delay_ns=base.get("real_delay_ns") if best is base_node else best.get("real_delay_ns"),
         real_delay_method=base.get("real_delay_method"));
    if limit is None: report['delay_constraint']='none'
    dump(folder/'report.json',report); return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--demo-root',required=True,type=Path); p.add_argument('--cases',nargs='+',type=int,choices=range(1,9),default=list(range(1,9))); p.add_argument('--mode',choices=MODES,default='balanced'); p.add_argument('--variant',choices=['full','fixed'],default='full'); p.add_argument('--out',type=Path,default=Path('runs/d_v1')); p.add_argument('--env',default='.env.d'); p.add_argument('--yosys',default=os.getenv('YOSYS_BIN','yosys')); p.add_argument('--liberty',type=Path); p.add_argument('--max-depth',type=int); p.add_argument('--max-candidates',type=int); p.add_argument('--token-budget',type=int,default=150000); p.add_argument('--max-output-tokens',type=int,default=4096); p.add_argument('--case-seconds',type=int,default=1800); p.add_argument('--timeout',type=int,default=300); p.add_argument('--rules-only',action='store_true'); p.add_argument('--formal',action='store_true'); p.add_argument('--allow-unverified-source',action='store_true',help='Allow official ZIP checkout without git metadata; manually verify origin.'); args=p.parse_args(argv)
    load_env(args.env, prefer_key=True); args.demo_root=args.demo_root.resolve(); args.liberty=args.liberty.resolve() if args.liberty else None
    if args.liberty and not args.liberty.is_file(): p.error('Liberty file does not exist')
    if not shutil.which(args.yosys): p.error('Yosys missing; install/configure --yosys')
    if not (args.demo_root/'equiv_agent.py').is_file(): p.error('Expected opti_demo/equiv_agent.py')
    for c in args.cases:
        if not (args.demo_root/'case'/f'case{c}'/'rtl.v').is_file(): p.error(f'Official case{c}/rtl.v missing')
    def git(*a):
        try: return subprocess.check_output(['git','-C',str(args.demo_root),*a],text=True,stderr=subprocess.DEVNULL).strip()
        except (OSError,subprocess.CalledProcessError): return None
    origin=git('remote','get-url','origin'); commit=git('rev-parse','HEAD'); dirty=git('status','--porcelain','--','case')
    official=bool(origin and re.fullmatch(r'(?:https://github\.com/|git@github\.com:)alex00153/opti_demo(?:\.git)?/?',origin,re.I))
    if origin and not official: p.error('Non-official Git remote: refusing to use team/local benchmark repository')
    if not official and not args.allow_unverified_source: p.error('Source must be official alex00153/opti_demo Git checkout. For official ZIP only, explicitly allow unverified source.')
    if dirty: p.error('Official case directory modified; restore clean checkout')
    if args.variant=='fixed' and args.rules_only: p.error('fixed variant requires LLM')
    if min(args.token_budget,args.max_output_tokens,args.case_seconds,args.timeout,args.max_candidates or 1)<=0: p.error('Budgets must be positive')
    root=(args.out/(time.strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6])).resolve(); root.mkdir(parents=True)
    rc,version=run([args.yosys,'-V'],root/'yosys_version.txt',30); dump(root/'manifest.json',{'origin':origin,'commit':commit,'official_origin_match':official,'cases':{str(c):sha(args.demo_root/'case'/f'case{c}'/'rtl.v') for c in args.cases},'config':{k:str(v) if isinstance(v,Path) else v for k,v in vars(args).items()},'liberty_sha256':sha(args.liberty) if args.liberty else None,'model':os.getenv('DEEPSEEK_MODEL') or os.getenv('LLM_MODEL')})
    reports=[]
    for c in dict.fromkeys(args.cases):
        try: reports.append(experiment(c,args,root))
        except Exception as e: reports.append(dict(case=c,status='experiment_error',error=str(e)))
        dump(root/'summary.json',reports)
    fields=sorted({k for r in reports for k in r});
    with (root/'summary.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(reports)
    print(f'Results: {root}'); return 1 if any('error' in r['status'] for r in reports) else 0
if __name__=='__main__': raise SystemExit(main())
