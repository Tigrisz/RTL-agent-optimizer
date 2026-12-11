import collections
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

_FF_PREFIXES = ("$dff", "$adff", "$sdff", "$dffe", "$adffe", "$sdffe", "$dlatch")


def strip_comments(s):
    return re.sub(r"//[^\n]*|/\*[\s\S]*?\*/", " ", s)


def quoted(p):
    return '"' + str(p).replace("\\", "/").replace('"', '\\"') + '"'


_VERILOG_KEYWORDS = {
    "if", "else", "begin", "end", "case", "casex", "casez", "endcase",
    "for", "while", "repeat", "forever", "always", "always_ff", "always_comb",
    "reg", "wire", "logic", "integer", "int", "localparam", "parameter",
    "default", "assign", "module", "endmodule", "posedge", "negedge",
}


def _extract_balanced_block(text, pos):
    """Extract a single Verilog statement or `begin ... end` block starting at or after pos."""
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if pos >= n:
        return "", pos
    if re.match(r"begin\b", text[pos:]):
        depth = 0
        start = pos
        for m in re.finditer(r"\b(?:begin|end)\b", text[pos:]):
            tok = m.group(0)
            if tok == "begin":
                depth += 1
            else:
                depth -= 1
                if depth == 0:
                    end_pos = pos + m.end()
                    return text[start:end_pos], end_pos
        return text[start:], n
    semi = text.find(";", pos)
    if semi < 0:
        return text[pos:], n
    return text[pos:semi + 1], semi + 1


def _extract_lhs_idents(block_text, ignore_vars):
    """Extract LHS assigned identifiers from a Verilog block (ignoring loop headers & keywords)."""
    cleaned = re.sub(r"\bfor\s*\([^)]*\)", " ", block_text)
    idents = set()
    for m in re.finditer(r"(?:^|[;\s])([A-Za-z_]\w*)(?:\s*\[[^\]]*\])*\s*(?:<=|(?<![<>=!~])=(?!=))", cleaned):
        name = m.group(1)
        if name not in _VERILOG_KEYWORDS and name not in ignore_vars:
            idents.add(name)
    return idents


def _detect_semantic_contracts(s, tags, counts):
    """Detect general RTL semantic contracts (never keyed on case names) to prevent formal failures."""
    contracts = []
    # Collect integer loop variables so they aren't mistaken for hardware registers.
    loop_vars = set()
    for m in re.finditer(r"\b(?:integer|int)\s+([^;]+);", s):
        for ident in re.findall(r"\b([A-Za-z_]\w*)\b", m.group(1)):
            if ident not in _VERILOG_KEYWORDS:
                loop_vars.add(ident)

    # Extract sequential always blocks.
    seq_blocks = []
    for m in re.finditer(r"\balways(?:_ff)?\s*@\s*\(([^)]*)\)", s):
        if re.search(r"\b(?:posedge|negedge)\b", m.group(1)):
            blk, _ = _extract_balanced_block(s, m.end())
            if blk:
                seq_blocks.append(blk)

    # 1) Blocking assignments inside sequential always blocks.
    has_seq_blocking = False
    for blk in seq_blocks:
        no_for = re.sub(r"\bfor\s*\([^)]*\)", " ", blk)
        for bm in re.finditer(r"(?:^|[;\s])([A-Za-z_]\w*)(?:\s*\[[^\]]*\])*\s*(?<![<>=!~])=(?!=)", no_for):
            if bm.group(1) not in _VERILOG_KEYWORDS and bm.group(1) not in loop_vars:
                has_seq_blocking = True
                break
        if has_seq_blocking:
            break
    if has_seq_blocking:
        contracts.append(
            "sequential_blocking_assign: Sequential always block uses blocking assignments (=) with intra-cycle "
            "read-after-write / sequential overwrite semantics. Do NOT blindly replace '=' with '<=' without "
            "preserving exact post-update values of dependent flags and registers."
        )

    # 2) Partial-reset registers: assigned in normal else-branch but omitted in reset branch.
    partial_reset = set()
    for blk in seq_blocks:
        for rm in re.finditer(r"\bif\s*\(([^)]*)\)", blk):
            cond = rm.group(1)
            if not re.search(r"\b(?:a?rst|s?rst|reset)(?:_?n)?\b", cond, re.I):
                continue
            # Ignore `if (rst == 0)` which is the non-reset branch itself.
            if re.search(r"(?:==\s*(?:1'b)?0)\b", cond) and not re.search(r"\b\w*_n\b", cond, re.I):
                continue
            rst_body, after_rst = _extract_balanced_block(blk, rm.end())
            rest = blk[after_rst:]
            em = re.match(r"\s*else\b(?:\s*if\s*\([^)]*\))?", rest)
            if not em:
                continue
            norm_body, _ = _extract_balanced_block(rest, em.end())
            rst_lhs = _extract_lhs_idents(rst_body, loop_vars)
            norm_lhs = _extract_lhs_idents(norm_body, loop_vars)
            if rst_lhs and norm_lhs:
                partial_reset.update(norm_lhs - rst_lhs)
    if partial_reset:
        names = ", ".join(sorted(partial_reset))
        contracts.append(
            f"partial_reset_registers: Registers [{names}] are updated in normal operation but NOT assigned in the "
            f"reset branch — they MUST retain their previous value during reset (NEVER force [{names}] to 0/1 on reset!)."
        )

    # 3) Explicit X don't-care outputs/assignments.
    if re.search(r"\d+'[bhdo]?x+\b", s, re.I):
        contracts.append(
            "explicit_x_dont_care: Source explicitly assigns X (don't-care) in some branches; preserve exact outputs "
            "on all defined cycles and valid handshakes, while safely simplifying X-assigned or unobservable paths."
        )

    # 4) Strict inequality in repeated compare-subtract chains (e.g. strict b < cand vs standard b <= cand).
    expr_s = re.sub(r"\[[^\]]*\]", "", s)
    strict_cmp_cnt = len(re.findall(r"(?<![<>=!])<(?!<|=)|(?<![<>=!])>(?!>|=)", expr_s))
    real_sub_cnt = len(re.findall(r"(?<!-)-(?!-)", expr_s))
    if "register" not in tags and strict_cmp_cnt >= 4 and real_sub_cnt >= 4:
        contracts.append(
            "strict_inequality_arith: Repeated compare-subtract stages use strict '<' or '>' (NOT '<=' or '>='); "
            "preserve exact tie/equality boundary behavior (do NOT replace with native '/' or '%' operators)."
        )

    return contracts


def _detect_partial_bit_read_regs(s):
    """Detect wide registers (width >= 4) whose only read references are single-bit indexes (e.g. x_save[7])."""
    wide_regs = {}
    for m in re.finditer(r"\breg\s*\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*([^;]+);", s):
        hi, lo = int(m.group(1)), int(m.group(2))
        if abs(hi - lo) + 1 < 4:
            continue
        for decl in m.group(3).split(","):
            nm = re.match(r"\s*([A-Za-z_]\w*)\s*$", decl)
            if nm and nm.group(1) not in _VERILOG_KEYWORDS:
                wide_regs[nm.group(1)] = abs(hi - lo) + 1
    narrow_candidates = []
    for name in sorted(wide_regs):
        # Skip if it's an output port (output reg)
        if re.search(rf"\boutput\s+reg\b[^;]*\b{re.escape(name)}\b", s):
            continue
        # Find all occurrences not immediately followed by <= or = (i.e. RHS reads) and not in reg decl
        reads = []
        for rm in re.finditer(rf"\b{re.escape(name)}\b(\s*\[\s*[^\]]+\s*\])?", s):
            # Ignore declaration line (`reg [...] name`)
            before = s[max(0, rm.start() - 40):rm.start()]
            if re.search(r"\breg\s*\[[^\]]+\]\s*(?:[A-Za-z_]\w*\s*,\s*)*$", before):
                continue
            after = s[rm.end():rm.end() + 12]
            if re.match(r"\s*(?:<=|(?<![<>=!~])=(?!=))", after):
                continue
            reads.append((rm.group(1) or "").strip())
        if reads and all(re.fullmatch(r"\[\s*\d+\s*\]", idx) for idx in reads):
            uniq_bits = sorted(set(reads))
            if len(uniq_bits) <= 2:
                narrow_candidates.append(f"{name}{''.join(uniq_bits)}")
    return narrow_candidates


def _detect_structural_hints(s, tags, counts, ff_bits=0):
    """Detect general structural optimization patterns (never keyed on case names)."""
    hints = []
    # Strip bit-slice brackets `[N-1:0]` before counting true arithmetic/comparison ops.
    expr_s = re.sub(r"\[[^\]]*\]", "", s)
    real_add_cnt = len(re.findall(r"(?<!\+)\+(?!\+)", expr_s))
    real_sub_cnt = len(re.findall(r"(?<!-)-(?!-)", expr_s))
    real_mul_cnt = len(re.findall(r"(?<!\()\*", expr_s))
    strict_cmp_cnt = len(re.findall(r"(?<![<>=!])<(?!<|=)|(?<![<>=!])>(?!>|=)", expr_s))
    is_cmp_sub_chain = ("register" not in tags and strict_cmp_cnt >= 4 and real_sub_cnt >= 4)

    if "pipeline" in tags and "add" in tags and (ff_bits >= 64 or len(re.findall(r"_ff\d*\b", s, re.I)) >= 4):
        hints.append(
            "operand_delay_chain: Replace paired W-bit operand delay chains (a_k, b_k) with a single precomputed (W+1)-bit partial-sum delay chain (sum_k = a_k + b_k) "
            "to cut flip-flop area ~15-30% — do NOT keep the redundant a_k/b_k delay FFs once replaced! "
            "Keep adders simple on pass 1 and NEVER collapse multi-stage pipelined adders into a single-cycle wide combinational adder; "
            "if original operand delay FFs were un-gated, keep the replacement partial-sum delay FFs un-gated too, and preserve exact stage_en gating and output-slice delay-register stage counts."
        )
    if "register" not in tags and not is_cmp_sub_chain and (real_add_cnt + real_sub_cnt) >= 3 and counts.get("mux", 0) >= 3:
        hints.append(
            "duplicated_branch_arith: Share identical branch sums (a+b / b+a) into one adder and keep a-b separate "
            "(avoid gating >=24-bit operands with a single high-fanout 1-bit control net). "
            "For zero-check on a W-bit unsigned magnitude sum (ma+mb == 0, excluding sign bit), use carry-free Zero-Sum Anticipation: "
            "zsa = (ma ^ mb) ^ {(ma[W-2:0] | mb[W-2:0]), 1'b0}; sum_is_zero = ~(|zsa); (ensure W matches the magnitude slice width and preserve exact sign/zero-suppression on every branch)."
        )
    if is_cmp_sub_chain:
        hints.append(
            "compare_subtract_chain: Repeated strict '>' compare-subtract stages form a deep chain. "
            "NEVER serialize |diff OR-reduction after subtraction (inflates delay +45%). "
            "Instead: precompute W-bit invariants `nb = ~B` and `negB = nb + 1` once outside the chain; "
            "in each (W+1)-bit stage `cand = {rem, bit}`, run compare and W-bit subtract in parallel using carry-out MSB: "
            "`sum_nb = {1'b0, cand[W-1:0]} + {1'b0, nb}; gt = cand[W] | sum_nb[W]; rem = gt ? (cand[W-1:0] + negB) : cand[W-1:0];` "
            "(keep the initial W-bit stage's exact strict '>' tie behavior intact; NEVER use `sum > 0` or 2's-comp `a+(-b)` for strict '>')."
        )
    if "register" in tags and ("memory" in tags or re.search(r"\d+'[bh]x\b", s, re.I)):
        hints.append(
            "small_memory_or_x_output: Keep the existing synchronous array reset loop, original pointer register width, and single-block blocking assignment control flow "
            "(do NOT recode as a shift register, do NOT split a 3-bit pointer into a 2-bit index + flag, and do NOT rewrite blocking sequential flag updates into a separate combinational next-state block, which breaks partial-reset/flag retention). "
            "Remove unobservable clear-on-pop memory writes (popped slot overwritten before next read) and simplify flag/pointer decode cleanly (e.g. MSB check for a power-of-two bound and concise zero/non-zero check) while preserving exact reset and blocking order."
        )
    if "register" not in tags and "add" in tags and re.search(r"\bcase\s*\(", s):
        hints.append(
            "late_conditional_increment: Precompute inc = wide_vec + 1'b1 in parallel with 1-bit flag decode, then select (flag ? inc : wide_vec) via a final MUX to cut delay ~20-30%. "
            "For W>=16-bit incrementers, split into 2-segment (W/2+W/2) parallel Carry-Select increment (lo_inc=lo+1, hi_inc=hi+1, inc={(&lo)?hi_inc:hi, lo_inc}) before the final MUX."
        )
    narrow_regs = _detect_partial_bit_read_regs(s)
    if "register" in tags and narrow_regs:
        hints.append(
            f"partial_bit_read_registers: Wide register(s) [{', '.join(narrow_regs)}] are only read at 1-2 bit positions; "
            "compress them to 1-bit sign/flag FFs and use XOR+carry conditional negation while keeping counter timing, shift registers, and partial-reset registers intact."
        )
    if (
        "register" in tags
        and "memory" not in tags
        and "<=" in s
        and real_add_cnt >= 1
        and re.search(r"\belse\s+if\s*\([^)]*&&[^)]*\)", s)
    ):
        hints.append(
            "shared_enable_accumulator: Repeated enable guards (else if (en && cond) ... else if (en) ...) detected in sequential adder/counter logic. "
            "Note: Yosys already eliminates unused duplicate registers automatically — do NOT stop at deleting dead registers! "
            "Factor the shared enable `if (en)` outside the inner `if (cond)`, keep the inner condition `cond` (e.g. first-cycle / max-count check) as a pure counter test "
            "(do NOT redundantly fold the outer `en` guard into `cond`, which pushes `en` onto the data MUX critical path), size all counter/reset/operand literals to exact register widths "
            "(e.g. explicit zero-extension for narrower inputs, `&count` for max-count), rely on natural wrap-around (`count <= count + 1`) for 2^k-modulus counters "
            "to remove redundant reset-to-zero compare/MUXes, and precompute `sum_next = acc + in` in parallel with `cond` "
            "so the 2:1 select mux sits AFTER the adder (do NOT gate `acc` before the adder, which pushes `cond` onto the carry chain and hurts delay)."
        )
    if real_mul_cnt >= 1:
        hints.append(
            "multiplier_or_mac: Multiplication detected. Replace constant multiplies with minimal shift-add/CSD expressions, "
            "share mutually-exclusive multipliers across branches via operand muxing, isolate unused multiplier operands, "
            "and balance downstream adder/MAC accumulation trees while preserving exact bit-widths and signedness."
        )
    if "register" in tags and "memory" not in tags and re.search(r"\bcase[xz]?\s*\(", s):
        hints.append(
            "fsm_state_decode: Sequential case-based state/control decode detected. Factor shared enable/reset guards, "
            "hoist common subexpressions across case arms, simplify redundant next-state and output decode logic, "
            "and preserve exact reset state values and cycle-by-cycle latency."
        )
    if "register" not in tags and not is_cmp_sub_chain and (real_add_cnt + real_sub_cnt + real_mul_cnt) == 0 and counts.get("mux", 0) >= 6:
        hints.append(
            "wide_mux_or_priority: Deep combinational mux/priority tree detected without wide arithmetic. "
            "Balance chained if/else-if priority selects into a shallow parallel/binary tree, factor common decode conditions, "
            "and simplify mutually-exclusive or don't-care branches."
        )
    return hints


def analyze(path, top=None, yosys="yosys"):
    s = strip_comments(Path(path).read_text(encoding="utf-8"))
    modules = re.findall(r"\bmodule\s+(\w+)", s)
    # Only infer for a single-module file; callers supply top otherwise.
    top = top or (modules[0] if len(modules) == 1 else None)
    patterns = {
        "add": r"(?<!\+)\+(?!\+)",
        "sub": r"(?<!-)-(?!-)",
        "mul": r"(?<!\()\*",
        "shift": r"<<|>>",
        "compare": r"==|!=|>=|<=|(?<![<>])[<>](?![<>])",
        "mux": r"\?|\b(?:case|if)\b",
        "register": r"\b(?:posedge|negedge)\b",
        "memory": r"\]\s*\w+\s*\[",
        "logic": r"[&|^]",
    }
    counts = {k: len(re.findall(v, s)) for k, v in patterns.items()}
    tags = {k for k, v in counts.items() if v}
    if tags & {"add", "sub", "mul"}:
        tags.add("arithmetic")
    if len(re.findall(r"\balways(?:_ff)?\s*@\s*\(\s*posedge\b", s)) >= 2:
        tags.add("pipeline")
    profile = {
        "top": top,
        "modules": modules,
        "tags": sorted(tags),
        "source_counts": counts,
        "netlist_status": "unavailable",
        "cells": {},
        "ff_count": 0,
        "ff_bits": 0,
        "structural_hints": _detect_structural_hints(s, tags, counts, 0),
        "semantic_contracts": _detect_semantic_contracts(s, tags, counts),
        "ports": None,
        "parameters": None,
    }
    if not shutil.which(yosys) or not top or not re.fullmatch(r"[A-Za-z_][\w$]*", top):
        return profile
    try:
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "n.json"
            sync_check = "; async2sync; check -assert" if "register" in tags else ""
            script = (
                f"read_verilog -sv {quoted(Path(path).resolve())}; "
                f"hierarchy -check -top {top}; proc; flatten; opt; check -assert; write_json {quoted(dest)}{sync_check}"
            )
            p = subprocess.run([yosys, "-Q", "-T", "-p", script], capture_output=True, text=True, timeout=45)
            if p.returncode:
                profile.update(netlist_status="error", error=p.stderr[-1000:] or p.stdout[-1000:])
                return profile
            m = json.loads(dest.read_text(encoding="utf-8"))["modules"][top]
            cells = m.get("cells", {})
            hist = collections.Counter(c["type"] for c in cells.values())
            ff_count = 0
            ff_bits = 0
            for c in cells.values():
                if c.get("type", "").startswith(_FF_PREFIXES):
                    ff_count += 1
                    ff_bits += len(c.get("connections", {}).get("Q", ()))
            if ff_bits >= 48:
                tags.add("pipeline")
            profile.update(
                netlist_status="success",
                cells=dict(hist),
                ff_count=ff_count,
                ff_bits=ff_bits,
                ports={
                    k: {
                        "direction": v["direction"],
                        "width": len(v["bits"]),
                        "signed": v.get("signed", 0),
                        "offset": v.get("offset", 0),
                        "upto": v.get("upto", 0),
                    }
                    for k, v in m["ports"].items()
                },
                port_order=list(m["ports"]),
                parameters=m.get("parameter_default_values", {}),
                wide_cells=sorted(
                    [
                        {
                            "name": k,
                            "type": c["type"],
                            "widths": {n: len(bits) for n, bits in c.get("connections", {}).items()},
                        }
                        for k, c in cells.items()
                    ],
                    key=lambda c: max(c["widths"].values(), default=0),
                    reverse=True,
                )[:12],
            )
            for kind, types in {
                "add": ("$add",),
                "sub": ("$sub",),
                "compare": ("$gt", "$ge", "$lt", "$le", "$eq"),
                "mux": ("$mux", "$pmux"),
                "shift": ("$shl", "$shr", "$sshl", "$sshr"),
                "register": _FF_PREFIXES,
                "memory": ("$mem",),
            }.items():
                if any(any(t.startswith(x) for x in types) for t in hist):
                    tags.add(kind)
            profile["tags"] = sorted(tags)
            profile["structural_hints"] = _detect_structural_hints(s, tags, counts, ff_bits)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
        profile.update(netlist_status="error", error=str(e)[:1000])
    return profile
