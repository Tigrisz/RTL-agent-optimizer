import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from .analyzer import analyze, strip_comments
from .llm_client import LLMError, generate as llm_generate, load_env
from .rule_rewriter import generate as rules_generate

RULES = json.loads(Path(__file__).with_name("rules.json").read_text(encoding="utf-8"))

_REGISTER_RULES = {"R21", "R18", "R22", "R17", "R24", "R23", "R20", "R19"}
_PIPELINE_CORE_RULES = {"R21", "R18", "R22"}
_TIMING_REPAIR_RULES = {"R07", "R08", "R09", "R12", "R16", "R22"}


def digest(s):
    return hashlib.sha256(re.sub(r"\s+", "", strip_comments(s)).encode()).hexdigest()


def result(status, **kw):
    return dict(status=status, candidate_path=None, strategy=None, error_type=None, error_log=None) | kw


def _merge_usage(u1, u2):
    if not isinstance(u1, dict) and not isinstance(u2, dict):
        return {}
    u1 = u1 if isinstance(u1, dict) else {}
    u2 = u2 if isinstance(u2, dict) else {}
    merged = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        v1 = u1.get(key)
        v2 = u2.get(key)
        if isinstance(v1, int) or isinstance(v2, int):
            merged[key] = (v1 if isinstance(v1, int) else 0) + (v2 if isinstance(v2, int) else 0)
    return merged or dict(u2 or u1)


def _parse_cex_uint(val_str):
    """Parse an unsigned integer from verifier value tokens like '-134217728(0xf8000000)', \"65'h29fe\", \"8'b1010\", or '82'."""
    s = (val_str or "").strip()
    if not s:
        return None
    m_paren = re.search(r"\(0x([0-9a-fA-F]+)\)", s)
    if m_paren:
        return int(m_paren.group(1), 16)
    m_vh = re.fullmatch(r"\d+'h([0-9a-fA-F_]+)", s, re.I)
    if m_vh:
        return int(m_vh.group(1).replace("_", ""), 16)
    m_vb = re.fullmatch(r"\d+'b([01_]+)", s, re.I)
    if m_vb:
        return int(m_vb.group(1).replace("_", ""), 2)
    m_hex = re.fullmatch(r"0x([0-9a-fA-F]+)", s, re.I)
    if m_hex:
        return int(m_hex.group(1), 16)
    if re.fullmatch(r"\d+", s):
        return int(s, 10)
    return None


def _format_xor_diff(gv, ov):
    gi = _parse_cex_uint(gv)
    oi = _parse_cex_uint(ov)
    if gi is None or oi is None:
        return ""
    xor = gi ^ oi
    if xor == 0 or max(gi, oi) <= 1:
        return ""
    bits = [b for b in range(xor.bit_length()) if (xor >> b) & 1]
    if len(bits) == 1:
        return f", xor=0x{xor:x}, ONLY bit [{bits[0]}] differs"
    if len(bits) <= 4:
        return f", xor=0x{xor:x}, diff_bits={bits}"
    return f", xor=0x{xor:x}, {len(bits)} bits differ in [{bits[0]}..{bits[-1]}]"


def _summarize_counterexample(ver):
    """Translate verifier counterexample log into a focused mismatch diagnosis for repair."""
    if not isinstance(ver, dict) or ver.get("equivalent") is not False:
        return ""
    log = str(ver.get("error_log") or "")
    if not log:
        return ""
    step_m = re.search(r"\(step\s+(\d+)\)", log)
    step_str = f" at formal step {step_m.group(1)}" if step_m else ""
    gate_vals = dict(re.findall(r"\bgate_([A-Za-z_]\w*)=([^,\s]+)", log))
    gold_vals = dict(re.findall(r"\bgold_([A-Za-z_]\w*)=([^,\s]+)", log))
    in_vals = dict(re.findall(r"\bin_([A-Za-z_]\w*)=([^,\s]+)", log))
    diffs = []
    matches = []
    for sig in sorted(set(gate_vals) | set(gold_vals)):
        gv = gate_vals.get(sig)
        ov = gold_vals.get(sig)
        if gv is not None and ov is not None:
            if gv != ov:
                bit_note = _format_xor_diff(gv, ov)
                diffs.append(f"{sig} (candidate={gv} vs golden={ov}{bit_note})")
            else:
                matches.append(f"{sig}={ov}")
    if not diffs:
        return ""
    parts = [f"Counterexample diagnosis{step_str}: Mismatched outputs: {', '.join(diffs)}."]
    if matches:
        parts.append(f"Matching outputs: {', '.join(matches[:6])}.")
    if in_vals:
        in_str = ", ".join(f"{k}={v}" for k, v in sorted(in_vals.items())[:10])
        parts.append(f"Stimulus inputs: {in_str}.")
    parts.append("Fix the exact root cause of the mismatched output(s) while preserving all semantic contracts.")
    return "\n" + " ".join(parts)


def build_prompt(source, profile, rule, feedback, mode):
    recent = feedback.get("history", [])[-4:]
    compact = [
        {k: r.get(k) for k in ("strategy_id", "status", "gain", "equivalent", "area", "delay", "timing_met", "error_type")}
        for r in recent
    ]
    last = feedback.get("last") or {}
    ver = last.get("verify") or feedback.get("verify") or {}
    ev = last.get("evaluate") or feedback.get("evaluate") or {}
    last_eval = {
        k: ev.get(k)
        for k in ("status", "area", "delay", "delay_unit", "delay_ltp", "timing_met", "seq_area_ratio")
        if k in ev
    }
    if isinstance(ev.get("cell_area"), dict) and ev["cell_area"]:
        last_eval["cell_area"] = dict(list(ev["cell_area"].items())[:6])
    raw_base = feedback.get("baseline")
    compact_base = (
        {
            k: raw_base.get(k)
            for k in ("area", "delay", "delay_unit", "delay_ltp", "seq_area_ratio")
            if k in raw_base
        }
        if isinstance(raw_base, dict)
        else raw_base
    )
    cex_section = _summarize_counterexample(ver)
    raw_err = str(ver.get("error_log") or ev.get("error_log") or "")
    err_limit = 300 if cex_section else 650
    info = {
        "baseline": compact_base,
        "last_verify": {k: ver.get(k) for k in ("status", "equivalent", "error_type")},
        "error_excerpt": raw_err[-err_limit:] if raw_err else "",
        "last_evaluate": last_eval,
        "history": compact,
        "delay_limit": feedback.get("delay_limit"),
    }
    # Slim profile for prompt: omit verbose wide_cells, full port dicts, and duplicated hints/contracts.
    compact_profile = {
        "top": profile.get("top"),
        "tags": profile.get("tags"),
        "ff_count": profile.get("ff_count"),
        "ff_bits": profile.get("ff_bits"),
    }
    if isinstance(profile.get("cells"), dict) and profile["cells"]:
        top_cells = sorted(profile["cells"].items(), key=lambda kv: kv[1], reverse=True)[:8]
        compact_profile["cells"] = dict(top_cells)
    if profile.get("parameters"):
        compact_profile["parameters"] = profile["parameters"]

    register_guidance = ""
    if "register" in (profile.get("tags") or []):
        register_guidance = (
            "\nRegister/Pipeline guidance: You MAY add, remove, narrow, merge, or retime internal registers "
            "as long as external cycle-by-cycle I/O latency, reset, and every observable output cycle match 100%."
        )
    timing_guidance = ""
    if mode == "timing_repair":
        timing_guidance = (
            "\nTiming repair: Current RTL cut area but exceeded delay_limit. "
            "Shorten the critical path (balanced tree, segmented carry, parallel decode, or retiming) while keeping area gains."
        )
    elif mode == "delay_polish":
        timing_guidance = (
            "\nCOMPOUND DELAY POLISH INSTRUCTION: Current RTL ALREADY improved hardware score while critical-path delay has headroom. "
            "KEEP all existing area/FF/semantic optimizations intact — do NOT alter FSM/counter/valid control logic, reset behavior, or register bit-widths, "
            "and NEVER break strict '>' boundaries or merge separate add/sub into a single high-fanout control-gated adder! "
            "ONLY rewrite the SINGLE reported critical-path W>=8-bit combinational adder/subtractor/incrementer `{CO, sum} = opA + opB` (W = sum width; "
            "do NOT expand multiple off-critical-path adders into CSA, which risks exceeding the +10% area guardrail) as a TRUE PARALLEL 2-segment Carry-Select "
            "using L = W/2 and H = W - L (binding BOTH full W-bit operands first so no MSB is dropped, and sizing `lo_sum` to EXACTLY L bits, NOT L+1): "
            "`wire [W-1:0] csa_a = opA; wire [W-1:0] csa_b = opB; "
            "wire [L-1:0] lo_sum; wire lo_co; assign {lo_co, lo_sum} = {1'b0, csa_a[L-1:0]} + {1'b0, csa_b[L-1:0]}; "
            "wire [H:0] hi0 = {1'b0, csa_a[W-1:L]} + {1'b0, csa_b[W-1:L]}; "
            "wire [H:0] hi1 = {1'b0, csa_a[W-1:L]} + {1'b0, csa_b[W-1:L]} + 1'b1; "
            "assign {CO, sum} = {(lo_co ? hi1 : hi0), lo_sum};` "
            "(NEVER serialize `hi1 = hi0 + 1`, NEVER use `(a+b) >> L` which truncates carry to 0 in Verilog, NEVER size `lo_sum` to L+1 bits, "
            "and verify `{hi_sel, lo_sum}` total width `H+1+L` equals LHS `{CO, sum}` width `W+1` exactly)."
        )
    anti_dup = ""
    if compact:
        tried_summary = ", ".join(
            f"{r.get('strategy_id') or '?'}:{r.get('status')}(eq={r.get('equivalent')},area={r.get('area')},delay={r.get('delay')})"
            for r in compact
        )
        anti_dup = (
            f"\nPreviously tried: [{tried_summary}]. "
            "Do NOT repeat prior RTL or cosmetic edits; produce a genuinely distinct structural change."
        )
    hints = profile.get("structural_hints") or []
    hints_section = ""
    if hints:
        hints_section = "\nStructural opportunities:\n" + "\n".join(f"- {h}" for h in hints)
    contracts = profile.get("semantic_contracts") or []
    contracts_section = ""
    if contracts:
        contracts_section = (
            "\nCRITICAL SEMANTIC CONTRACTS (NEVER VIOLATE):\n"
            + "\n".join(f"- {c}" for c in contracts)
        )
    cp_info = ev.get("critical_path")
    if not cp_info and isinstance(raw_base, dict):
        cp_info = raw_base.get("critical_path")
    cp_section = ""
    if isinstance(cp_info, dict) and (cp_info.get("start") or cp_info.get("end")):
        cp_section = (
            f"\nCritical path: {cp_info.get('start')} -> {cp_info.get('end')} "
            f"(len={cp_info.get('length')}, ltp={last_eval.get('delay_ltp')})."
        )
    plateau_section = ""
    if feedback.get("metric_plateau"):
        plateau_section = (
            "\nNETLIST PLATEAU DETECTED: Recent edits gave nearly identical (area, delay). "
            "Yosys ALREADY deletes unused/duplicate registers automatically — do NOT repeat dead-register cleanup! "
            "Apply a real active-datapath change (factor shared enables, move mux before adder, recode counter/decode, or restructure carry)."
        )
    unproven_section = ""
    ver_err_type = str(ver.get("error_type") or "").lower()
    ver_status = str(ver.get("status") or "").lower()
    last_hist_err = str((recent[-1].get("error_type") if recent else "") or "").lower()
    if ver_err_type == "unproven" or ver_status == "timeout" or last_hist_err == "unproven":
        unproven_section = (
            "\nFORMAL PROVABILITY FEEDBACK: The previous candidate altered datapath/register structure too deeply for formal induction to prove within budget (unproven/timeout). "
            "Keep original register boundaries, pipeline stages, and state encoding intact, and apply localized, step-by-step algebraically equivalent rewrites "
            "(e.g. replace each constant multiply in-place with shift-add without deeply re-associating across unrelated terms or registers) so formal equivalence proves quickly."
        )
    reasoner_hint = ""
    if feedback.get("use_reasoner"):
        reasoner_hint = "\nKeep reasoning concise; output JSON with keys strategy, semantic_risks, rtl."
    # Place static prefix (instructions + profile + contracts + hints + RTL) first to maximize LLM KV prefix cache hits,
    # and place per-iteration dynamic fields (mode, rule, feedback, critical path, counterexample) in the suffix.
    prompt = (
        "Optimize composite hardware score: 0.5*area_reduction + 0.3*delay_reduction with delay <= delay_limit.\n"
        "Preserve exact top-level ports (order/names/widths/signedness), parameters, arithmetic/X semantics, reset/clock/enable, and every observable cycle. "
        "Self-contained synthesizable Verilog/SV only; no blackboxes or simulation tasks.\n"
        "Return a compact JSON object with keys strategy (<=1 short sentence), semantic_risks (short list), rtl (complete source, omit verbose comments). No markdown.\n"
        f"Profile: {json.dumps(compact_profile, ensure_ascii=False)}"
        f"{contracts_section}"
        f"{hints_section}"
        f"{register_guidance}\n"
        f"RTL:\n{source}\n\n"
        f"Mode: {mode}\n"
        f"Primary strategy: {rule[0]} {rule[1]}: {rule[3]}\n"
        f"Feedback: {json.dumps(info, ensure_ascii=False, default=str)}"
        f"{cp_section}"
        f"{cex_section}"
        f"{timing_guidance}"
        f"{plateau_section}"
        f"{unproven_section}"
        f"{anti_dup}"
        f"{reasoner_hint}"
    )
    reference_rtl = feedback.get("reference_rtl")
    if mode in ("repair", "timing_repair") and isinstance(reference_rtl, str) and reference_rtl.strip():
        prompt += f"\n\nVerified reference RTL:\n{reference_rtl.strip()}"
    return prompt


class Optimizer:
    def __init__(self, outdir="runs/d_candidates", yosys="yosys", client=None, enable_llm=True):
        self.outdir = Path(outdir).resolve()
        self.yosys = yosys
        self.client = llm_generate if client is None else client
        self.enable_llm = enable_llm
        self.seen = set()
        self.seen_ids = {}
        self.attempts = {}
        self.rule_attempts = {}
        self.analysis_cache = {}

    def profile(self, path, top):
        key = (str(Path(path).resolve()), hashlib.sha256(Path(path).read_bytes()).hexdigest(), top)
        if key not in self.analysis_cache:
            self.analysis_cache[key] = analyze(path, top, self.yosys)
        return self.analysis_cache[key]

    def _rank_rules(self, p, history, scope, mode, seq_ratio, metric_plateau=False):
        tags = set(p.get("tags") or [])
        ff_bits = p.get("ff_bits") or 0
        seq_heavy = (isinstance(seq_ratio, (int, float)) and seq_ratio >= 0.35) or ("pipeline" in tags)
        last_tags = set()
        if metric_plateau and history:
            last_rid = history[-1].get("strategy_id")
            for r in RULES:
                if r[0] == last_rid:
                    last_tags = set(r[2])
                    break

        def priority(r):
            rid, _name, rtags, _desc = r
            matches = len(set(rtags) & tags)
            rec = [h for h in history if h.get("strategy_id") == rid]
            measured = [h["gain"] for h in rec if isinstance(h.get("gain"), (float, int))]
            learned = sum(measured) / len(measured) if measured else 0.0
            fail_or_dup = sum(
                (h.get("equivalent") is False or bool(h.get("is_duplicate")) or h.get("status") == "failed")
                for h in rec
            )
            score = (
                2.0 * matches
                + 2.0 * learned
                - 4.0 * self.rule_attempts.get((scope, rid), 0)
                - 1.5 * fail_or_dup
            )
            if metric_plateau and last_tags and (set(rtags) & last_tags):
                score -= 2.5
            if seq_heavy and rid in _REGISTER_RULES:
                score += 2.5
            if "pipeline" in tags and ff_bits >= 64 and rid in _PIPELINE_CORE_RULES:
                score += 2.0
            if mode == "timing_repair" and rid in _TIMING_REPAIR_RULES:
                score += 3.5
            if mode == "delay_polish" and rid in ("R09", "R04", "R07"):
                score += 5.0
            return score

        return sorted(RULES, key=priority, reverse=True)

    def _validate_and_save(self, candidate, p, top, scope):
        """Run fast local safety/duplicate/Yosys-elaboration precheck and persist valid candidate."""
        h = digest(candidate)
        if (scope, h) in self.seen:
            return None, "duplicate", self.seen_ids.get((scope, h), "history"), None
        if not re.search(r"\bmodule\b", candidate) or re.search(
            r"`include\b|\$(?:system|fopen|readmem[hb]|finish|stop|display)\b|\b(?:blackbox|whitebox)\b",
            strip_comments(candidate),
            re.I,
        ):
            return None, "unsafe_or_incomplete_rtl", None, None
        folder = self.outdir / uuid.uuid4().hex
        folder.mkdir(parents=True)
        dest = folder / "candidate.v"
        dest.write_text(candidate + "\n", encoding="utf-8")
        cp = self.profile(dest, top)
        if cp["netlist_status"] == "error":
            return None, "syntax_or_elaboration", cp.get("error"), None
        if p["ports"] is not None and (
            p["ports"] != cp["ports"] or p.get("port_order") != cp.get("port_order") or p["parameters"] != cp["parameters"]
        ):
            return None, "interface_mismatch", None, None
        self.seen.add((scope, h))
        self.seen_ids[(scope, h)] = folder.name
        return (dest, folder, cp, h), None, None, None

    @staticmethod
    def _precheck_rank(parent_profile, cand_profile):
        """Prefer candidates whose Yosys pre-techmap FF bits or cell counts actually shrank or changed."""
        p_ff = parent_profile.get("ff_bits") or 0
        c_ff = cand_profile.get("ff_bits") or 0
        p_cells = sum((parent_profile.get("cells") or {}).values())
        c_cells = sum((cand_profile.get("cells") or {}).values())
        changed = 1 if (c_ff != p_ff or c_cells != p_cells or cand_profile.get("cells") != parent_profile.get("cells")) else 0
        return (changed, p_ff - c_ff, p_cells - c_cells)

    def optimize(self, current_rtl, feedback=None):
        fb = feedback or {}
        start = time.monotonic()
        usage = {}
        rid = None
        try:
            path = Path(current_rtl).resolve()
            src = path.read_text(encoding="utf-8")
            top = fb.get("top")
            p = self.profile(path, top)
            top = p["top"]
            scope = str(fb.get("run_id") or fb.get("golden_rtl") or path)
            parent = digest(src)
            if p["netlist_status"] == "error":
                return result("error", error_type="parent_analysis_error", error_log=p.get("error"))
            # Preserve baseline structural hints while still at low gain (< 0.02), so a partial
            # rewrite that alters surface syntax never drops key optimization opportunities.
            best_hw_val = fb.get("best_hw_score", 0.0)
            golden_rtl_str = fb.get("golden_rtl")
            if (
                isinstance(best_hw_val, (int, float))
                and best_hw_val < 0.02
                and isinstance(golden_rtl_str, str)
                and golden_rtl_str.strip()
            ):
                golden_path = Path(golden_rtl_str).resolve()
                if golden_path != path and golden_path.is_file():
                    gp = self.profile(golden_path, top)
                    g_hints = gp.get("structural_hints") or []
                    if g_hints:
                        cur_hints = list(p.get("structural_hints") or [])
                        merged_hints = list(cur_hints)
                        for gh in g_hints:
                            if gh not in merged_hints:
                                merged_hints.append(gh)
                        if len(merged_hints) > len(cur_hints):
                            p = dict(p)
                            p["structural_hints"] = merged_hints
            self.seen.add((scope, parent))
            self.seen_ids.setdefault((scope, parent), "parent")

            history = fb.get("history", [])
            last = fb.get("last") or {}
            ver = last.get("verify") or fb.get("verify") or {}
            ev = last.get("evaluate") or fb.get("evaluate") or {}
            base = fb.get("baseline") or {}
            seq_ratio = ev.get("seq_area_ratio")
            if seq_ratio is None and isinstance(base, dict):
                seq_ratio = base.get("seq_area_ratio")

            mode = "refine" if history else "explore"
            if fb.get("delay_polish"):
                mode = "delay_polish"
            if fb.get("timing_repair") or ev.get("timing_met") is False:
                mode = "timing_repair"
            if "repair" in fb:
                if fb["repair"]:
                    mode = "repair"
            elif ver.get("equivalent") is False:
                mode = "repair"

            options = [] if fb.get("variant") == "fixed" or mode in ("repair", "timing_repair", "delay_polish") else list(rules_generate(src))
            candidate = None
            strategy = None
            source = "rule"
            for rule_id, name, code in options:
                if (scope, digest(code)) not in self.seen:
                    rid, strategy, candidate = rule_id, name, code
                    break

            if candidate is None:
                if not self.enable_llm:
                    return result("failed", error_type="no_rule_candidate", error_log="No unused deterministic transform.")

                ranked = self._rank_rules(p, history, scope, mode, seq_ratio, metric_plateau=bool(fb.get("metric_plateau")))
                rule = ranked[0]
                rid = rule[0]
                self.attempts[(scope, parent, rid)] = self.attempts.get((scope, parent, rid), 0) + 1
                self.rule_attempts[(scope, rid)] = self.rule_attempts.get((scope, rid), 0) + 1
                if fb.get("variant") == "fixed":
                    rule = ["fixed", "generic", [], "Improve area and delay without changing functionality."]
                    rid = "fixed"
                max_tokens = int(fb.get("max_output_tokens", os.getenv("LLM_MAX_TOKENS", "4096")))
                if len(src) >= 2200:
                    max_tokens = max(max_tokens, 6144)
                timeout = int(float(fb.get("timeout", os.getenv("LLM_TIMEOUT_SECONDS", "90"))))
                temp = float(fb.get("temperature", 0.5))
                if fb.get("metric_plateau"):
                    temp = min(0.8, temp + 0.2)
                client_kwargs = {"max_tokens": max_tokens, "temperature": temp, "timeout": timeout}
                model_used = os.getenv("DEEPSEEK_MODEL") or os.getenv("LLM_MODEL")
                if fb.get("use_reasoner"):
                    reasoner_model = os.getenv("LLM_REASONER_MODEL", "deepseek-reasoner")
                    reasoner_cap = int(os.getenv("LLM_REASONER_MAX_TOKENS", "16384"))
                    client_kwargs["model"] = reasoner_model
                    client_kwargs["max_tokens"] = min(max(max_tokens, 8192), max(8192, reasoner_cap))
                    client_kwargs["timeout"] = max(timeout, 180)
                    model_used = reasoner_model

                # Lightweight dual-candidate parallel sampling (2 concurrent chat calls):
                # - dual_focus (heavy-FF iter 1 or delay_polish): pair top-2 aligned rules at T=0.35 & T=0.65 to boost hit rate without extra wall time
                # - hybrid repair/timing_repair: branch A repairs current candidate while branch B explores fresh from best.v
                # - general 0-gain rescue: pair 2 maximally diverse rule families
                if fb.get("dual_rescue") and fb.get("variant") != "fixed" and len(ranked) > 1 and not fb.get("use_reasoner"):
                    if fb.get("dual_focus") or mode == "delay_polish":
                        rule_b = ranked[1]
                    else:
                        r0_tags = set(rule[2])
                        rule_b = min(ranked[1:6], key=lambda r: len(set(r[2]) & r0_tags))
                    self.attempts[(scope, parent, rule_b[0])] = self.attempts.get((scope, parent, rule_b[0]), 0) + 1
                    self.rule_attempts[(scope, rule_b[0])] = self.rule_attempts.get((scope, rule_b[0]), 0) + 1
                    p_a = build_prompt(src, p, rule, fb, mode)
                    fresh_path_str = fb.get("fresh_explore_rtl_path")
                    if mode in ("repair", "timing_repair") and isinstance(fresh_path_str, str) and Path(fresh_path_str).is_file():
                        fresh_path = Path(fresh_path_str).resolve()
                        fresh_src = fresh_path.read_text(encoding="utf-8")
                        fresh_p = self.profile(fresh_path, top)
                        fb_b = dict(fb, repair=False, timing_repair=False)
                        fb_b.pop("reference_rtl", None)
                        p_b = build_prompt(fresh_src, fresh_p, rule_b, fb_b, "explore")
                    else:
                        p_b = build_prompt(src, p, rule_b, fb, mode)
                    if fb.get("dual_focus") or mode == "delay_polish":
                        kw_a = dict(client_kwargs, temperature=0.35)
                        kw_b = dict(client_kwargs, temperature=0.65)
                    else:
                        kw_a = dict(client_kwargs, temperature=max(0.35, min(0.55, temp)))
                        kw_b = dict(client_kwargs, temperature=min(0.85, temp + 0.2))

                    def _call_one(pr, kw, r_item):
                        try:
                            o_res, u_res = self.client(pr, **kw)
                            return (o_res, u_res, r_item, None)
                        except LLMError as exc:
                            return (None, getattr(exc, "usage", None), r_item, exc)

                    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                        f_a = pool.submit(_call_one, p_a, kw_a, rule)
                        f_b = pool.submit(_call_one, p_b, kw_b, rule_b)
                        raw_results = [f_a.result(), f_b.result()]

                    valid_items = []
                    last_err = None
                    last_fail_type = None
                    last_fail_log = None
                    for o_res, u_res, r_item, exc in raw_results:
                        usage = _merge_usage(usage, u_res)
                        if exc is not None:
                            last_err = exc
                            continue
                        cand_src = o_res["rtl"].strip()
                        strat_str = str(o_res.get("strategy") or r_item[1])[:300]
                        saved, err_t, err_l, _ = self._validate_and_save(cand_src, p, top, scope)
                        if saved is not None:
                            dest_s, folder_s, cp_s, h_s = saved
                            rank_key = self._precheck_rank(p, cp_s)
                            valid_items.append((rank_key, dest_s, folder_s, cp_s, h_s, strat_str, r_item[0]))
                        else:
                            last_fail_type, last_fail_log = err_t, err_l

                    if valid_items:
                        valid_items.sort(key=lambda item: item[0], reverse=True)
                        _, dest, folder, cp, h, strategy, rid = valid_items[0]
                        alt_cand = None
                        if len(valid_items) > 1:
                            _, a_dest, a_folder, _a_cp, a_h, a_strat, a_rid = valid_items[1]
                            alt_cand = {
                                "candidate_path": str(a_dest),
                                "candidate_id": a_folder.name,
                                "run_id": a_folder.name,
                                "strategy": a_strat,
                                "strategy_id": a_rid,
                                "candidate_hash": a_h,
                            }
                        meta = dict(
                            strategy=strategy,
                            strategy_id=rid,
                            source="llm",
                            parent_hash=parent,
                            candidate_hash=h,
                            usage=usage,
                            generation_time=round(time.monotonic() - start, 3),
                            verification_status="not_run",
                            model_used=model_used,
                            dual_rescue=True,
                        )
                        out = result(
                            "success",
                            candidate_path=str(dest),
                            precheck=cp["netlist_status"],
                            candidate_id=folder.name,
                            run_id=folder.name,
                            is_mock=False,
                            is_duplicate=False,
                            duplicate_of=None,
                            alt_candidate=alt_cand,
                            **meta,
                        )
                        (folder / "generation.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
                        return out
                    if last_fail_type is not None:
                        return result(
                            "failed",
                            strategy_id=rid,
                            error_type=last_fail_type,
                            error_log=str(last_fail_log or ""),
                            usage=usage,
                            generation_time=round(time.monotonic() - start, 3),
                            is_mock=False,
                            is_duplicate=(last_fail_type == "duplicate"),
                        )
                    if last_err is not None:
                        last_err.usage = usage
                        raise last_err

                prompt = (
                    build_prompt(src, p, rule, fb, mode)
                    if fb.get("variant") != "fixed"
                    else "Return JSON with complete equivalent rtl, optimize synthesized area without increasing delay, preserve ports and cycles. RTL:\n"
                    + src
                )
                obj, usage = self.client(prompt, **client_kwargs)
                candidate = obj["rtl"].strip()
                strategy = str(obj.get("strategy") or rule[1])[:300]
                source = "llm"

                # Duplicate recovery: retry once with the next highest-ranked rule before giving up.
                # Skip costly duplicate retries when carrying a full reference_rtl repair prompt.
                skip_dup_retry = mode in ("repair", "timing_repair") and bool(fb.get("reference_rtl"))
                if (scope, digest(candidate)) in self.seen and fb.get("variant") != "fixed" and len(ranked) > 1 and not skip_dup_retry:
                    retry_rule = ranked[1]
                    retry_rid = retry_rule[0]
                    self.attempts[(scope, parent, retry_rid)] = self.attempts.get((scope, parent, retry_rid), 0) + 1
                    self.rule_attempts[(scope, retry_rid)] = self.rule_attempts.get((scope, retry_rid), 0) + 1
                    dup_note = (
                        "\nCRITICAL: Previous repair output was byte-for-byte identical to the broken candidate; "
                        "you MUST fix the exact counterexample bug or cleanly rewrite from reference semantics."
                        if mode in ("repair", "timing_repair")
                        else "\nCRITICAL: Previous attempt produced duplicate RTL; apply a genuinely different structural transformation."
                    )
                    retry_prompt = build_prompt(src, p, retry_rule, fb, mode) + dup_note
                    retry_kwargs = dict(client_kwargs)
                    retry_kwargs["temperature"] = min(0.85, temp + 0.30)
                    try:
                        obj2, usage2 = self.client(retry_prompt, **retry_kwargs)
                        usage = _merge_usage(usage, usage2)
                        rid = retry_rid
                        candidate = obj2["rtl"].strip()
                        strategy = str(obj2.get("strategy") or retry_rule[1])[:300]
                    except LLMError as e2:
                        usage = _merge_usage(usage, getattr(e2, "usage", None))

            h = digest(candidate)
            meta = dict(
                strategy=strategy,
                strategy_id=rid,
                source=source,
                parent_hash=parent,
                candidate_hash=h,
                usage=usage,
                generation_time=round(time.monotonic() - start, 3),
                verification_status="not_run",
                model_used=model_used if source == "llm" else None,
            )
            if (scope, h) in self.seen:
                return result(
                    "failed",
                    error_type="duplicate",
                    error_log="Repeated RTL",
                    is_mock=False,
                    is_duplicate=True,
                    duplicate_of=self.seen_ids.get((scope, h), "history"),
                    **meta,
                )
            self.seen.add((scope, h))

            # Reject non-synthesizable / external dependencies; Yosys and B are final gates.
            if not re.search(r"\bmodule\b", candidate) or re.search(
                r"`include\b|\$(?:system|fopen|readmem[hb]|finish|stop|display)\b|\b(?:blackbox|whitebox)\b",
                strip_comments(candidate),
                re.I,
            ):
                return result("failed", error_type="unsafe_or_incomplete_rtl", is_mock=False, is_duplicate=False, **meta)

            folder = self.outdir / uuid.uuid4().hex
            folder.mkdir(parents=True)
            dest = folder / "candidate.v"
            dest.write_text(candidate + "\n", encoding="utf-8")
            cp = self.profile(dest, top)
            if cp["netlist_status"] == "error":
                return result(
                    "failed",
                    error_type="syntax_or_elaboration",
                    error_log=cp.get("error"),
                    is_mock=False,
                    is_duplicate=False,
                    **meta,
                )
            if p["ports"] is not None and (
                p["ports"] != cp["ports"] or p.get("port_order") != cp.get("port_order") or p["parameters"] != cp["parameters"]
            ):
                return result("failed", error_type="interface_mismatch", is_mock=False, is_duplicate=False, **meta)

            self.seen_ids[(scope, h)] = folder.name
            out = result(
                "success",
                candidate_path=str(dest),
                precheck=cp["netlist_status"],
                candidate_id=folder.name,
                run_id=folder.name,
                is_mock=False,
                is_duplicate=False,
                duplicate_of=None,
                **meta,
            )
            (folder / "generation.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
            return out
        except LLMError as e:
            return result(
                "timeout" if e.kind == "api_timeout" else "error",
                strategy_id=rid,
                error_type=e.kind,
                error_log=str(e),
                usage=getattr(e, "usage", usage) or usage,
                generation_time=round(time.monotonic() - start, 3),
                is_mock=False,
                is_duplicate=False,
            )
        except (OSError, ValueError, KeyError, TypeError) as e:
            return result(
                "error",
                error_type="generation_error",
                error_log=str(e),
                usage=usage,
                strategy_id=rid,
                is_mock=False,
                is_duplicate=False,
            )

    def optimize_batch(self, current_rtl, feedback=None, max_candidates=3):
        return [self.optimize(current_rtl, feedback) for _ in range(max_candidates)]


_default = None
_optimizers = {}


def _load_default_envs():
    repo_root = Path(__file__).resolve().parents[2]
    d_env = os.getenv("D_ENV_FILE")
    if d_env:
        load_env(d_env)
    for name in (".env", ".env.d", "tools.env"):
        load_env(repo_root / name)


def _compute_gain(baseline, ev):
    if not isinstance(baseline, dict) or not isinstance(ev, dict) or ev.get("status") != "success":
        return None
    b_area = baseline.get("area")
    b_delay = baseline.get("delay")
    c_area = ev.get("area")
    c_delay = ev.get("delay")
    if not (isinstance(b_area, (int, float)) and b_area > 0 and isinstance(c_area, (int, float))):
        return None
    if not (isinstance(b_delay, (int, float)) and isinstance(c_delay, (int, float))):
        return None
    delay_gain = ((b_delay - c_delay) / float(b_delay)) if b_delay > 0 else 0.0
    return round(0.5 * (1.0 - c_area / b_area) + 0.3 * delay_gain, 6)


def _read_history(path):
    p = Path(path)
    if not p.is_file():
        return []
    entries = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                entries.append(obj)
        except ValueError:
            continue
    return entries


def _write_history(path, entries):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entries)
    p.write_text(text, encoding="utf-8")


def _update_history_with_feedback(entries, fb):
    cid = fb.get("candidate_id")
    ver = fb.get("verify") or {}
    ev = fb.get("evaluate") or {}
    if not entries or (not ver and not ev):
        return False
    target = None
    if cid:
        for item in reversed(entries):
            if item.get("candidate_id") == cid or item.get("run_id") == cid:
                target = item
                break
    if target is None:
        target = entries[-1]
    if ver:
        target["equivalent"] = ver.get("equivalent")
        if ver.get("error_type"):
            target["error_type"] = ver.get("error_type")
    if ev:
        target["area"] = ev.get("area")
        target["delay"] = ev.get("delay")
        target["timing_met"] = ev.get("timing_met")
        if ev.get("error_type"):
            target["error_type"] = ev.get("error_type")
        gain_val = _compute_gain(fb.get("baseline"), ev)
        if gain_val is not None:
            target["gain"] = gain_val
    return True


def optimize(current_rtl, feedback=None, context=None, history_path=None, backend=None):
    global _default
    if backend == "mock":
        started = time.monotonic()
        outdir = (
            Path(history_path).resolve().parent
            if history_path
            else Path(os.getenv("D_OUTDIR", "runs/d_candidates")).resolve()
        )
        folder = outdir / f"iter_mock_{uuid.uuid4().hex[:8]}"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / "candidate.v"
        shutil.copyfile(current_rtl, dest)
        return {
            "status": "success",
            "candidate_path": str(dest),
            "strategy": "mock_copy_input",
            "error_type": None,
            "error_log": None,
            "run_id": folder.name,
            "candidate_id": folder.name,
            "is_mock": True,
            "feedback_is_mock": True,
            "is_duplicate": False,
            "duplicate_of": None,
            "usage": None,
            "generation_time": round(time.monotonic() - started, 3),
            "verification_status": "not_run",
        }

    _load_default_envs()
    yosys_bin = os.getenv("YOSYS_BIN") or "yosys"
    if history_path is not None:
        outdir = Path(history_path).resolve().parent
        key = (str(outdir), yosys_bin)
        opt = _optimizers.get(key)
        if opt is None:
            opt = Optimizer(outdir, yosys_bin)
            _optimizers[key] = opt
    else:
        if _default is None:
            _default = Optimizer(os.getenv("D_OUTDIR", "runs/d_candidates"), yosys_bin)
        opt = _default

    fb = dict(feedback or {})
    ctx = context or {}
    if not fb.get("top") and ctx.get("top"):
        fb["top"] = ctx["top"]
    if not fb.get("run_id") and history_path is not None:
        fb["run_id"] = str(Path(history_path).resolve().parent)
    if "delay_limit" not in fb and isinstance(ctx.get("constraints"), dict) and "delay_limit" in ctx["constraints"]:
        fb["delay_limit"] = ctx["constraints"]["delay_limit"]
    if isinstance(fb.get("baseline"), dict) and "evaluate" in fb["baseline"]:
        fb.setdefault("golden_rtl", fb["baseline"].get("rtl"))
        fb["baseline"] = fb["baseline"].get("evaluate")

    entries = None
    if history_path is not None:
        entries = _read_history(history_path)
        if _update_history_with_feedback(entries, fb):
            _write_history(history_path, entries)
        fb.setdefault("history", entries)

    out = opt.optimize(current_rtl, fb)

    if history_path is not None:
        entries = entries if entries is not None else []
        entries.append(
            {
                "run_id": out.get("run_id") or out.get("candidate_id"),
                "candidate_id": out.get("candidate_id"),
                "strategy": out.get("strategy"),
                "strategy_id": out.get("strategy_id"),
                "status": out.get("status"),
                "candidate_path": out.get("candidate_path"),
                "candidate_hash": out.get("candidate_hash"),
                "is_duplicate": bool(out.get("is_duplicate")),
                "error_type": out.get("error_type"),
                "equivalent": None,
                "area": None,
                "delay": None,
                "timing_met": None,
                "gain": None,
            }
        )
        _write_history(history_path, entries)

    return out


def optimize_batch(current_rtl, feedback=None, max_candidates=3):
    return [optimize(current_rtl, feedback) for _ in range(max_candidates)]
