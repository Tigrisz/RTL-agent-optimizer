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
    if counts.get("compare", 0) >= 4 and counts.get("sub", 0) >= 4:
        if re.search(r"(?<![<>=!])<(?!<|=)|(?<![<>=!])>(?!>|=)", s):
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
    if "pipeline" in tags and "add" in tags and (ff_bits >= 64 or len(re.findall(r"_ff\d*\b", s, re.I)) >= 4):
        hints.append(
            "operand_delay_chain: Multiple operand segments appear to be delayed across pipeline registers before addition; "
            "precompute widened (W+1) partial sums before the delay chain to cut flip-flop area ~15-30% while keeping cycle-exact latency, enable, and reset "
            "(keep each adder expression simple on the first pass; delay-polishing via Carry-Select can be applied in a follow-up pass)."
        )
    if "register" not in tags and (counts.get("add", 0) + counts.get("sub", 0)) >= 3 and counts.get("mux", 0) >= 3:
        hints.append(
            "duplicated_branch_arith: Mutually exclusive branches repeat add/sub operations. "
            "(1) Deduplicate identical branch operations (e.g. a+b and b+a -> single shared mag_sum = a+b, and separate mag_diff = a-b). "
            "WARNING: for wide (>=24-bit) add/sub, AVOID gating all operand bits with a single 1-bit sign-control net (sel ? ~b : b) as high fanout on sel inflates ABC stime delay +40-50%! "
            "(2) If checking whether a wide sum equals zero ((a+b)[W-1:0] == 0), use Zero-Sum Anticipation (ZSA) WITHOUT carry propagation: "
            "zsa = (a ^ b) ^ {(a[W-2:0] | b[W-2:0]), 1'b0}; sum_is_zero = ~(|zsa); — cuts critical path delay ~10-15% AND lowers area!"
        )
    if counts.get("compare", 0) >= 4 and counts.get("sub", 0) >= 4:
        hints.append(
            "compare_subtract_chain: Repeated compare-and-subtract stages form a deep combinational critical path. "
            "NEVER serialize a wide OR-reduction (|diff) after subtraction (inflates delay +45%). "
            "Best delay+area pattern for repeated strict (cand > B) & truncated (cand - B) chains: "
            "(1) Precompute invariant nb = ~B and negB = nb + 1 ONCE outside the chain; "
            "(2) For each (W+1)-bit {msb, low[W-1:0]} vs W-bit unsigned B stage, reduce both comparator and subtractor to W bits in PARALLEL: "
            "gt = msb | (({1'b0, low} + {1'b0, nb})[W]) (1's-complement carry gives exact strict low > B!) "
            "and diff = low + negB (WARNING: low + ~B = low - B - 1, NEVER use it directly as diff without +1!), then select rem = gt ? diff : low; "
            "(3) Remove dead signals and redundant width extensions."
        )
    if "memory" in tags or re.search(r"\d+'[bh]x\b", s, re.I):
        hints.append(
            "small_memory_or_x_output: Small storage array or explicit X don't-care output detected. "
            "AVOID shift-register recoding (3-way hold/up/down muxes worsen area and delay) and KEEP existing synchronous reset-clearing loops on the storage array "
            "(removing array reset adds !rst gating in series with pointer decode and inflates delay ~25%). "
            "Instead: (1) REMOVE unobservable clear-on-pop writes (writing 0 to a popped array slot overwritten before next read — reduces BOTH area and delay); "
            "(2) Simplify pointer/flag decode and enable expressions while strictly preserving partial-reset register retention and blocking-assignment order."
        )
    if "register" not in tags and "add" in tags and re.search(r"\bcase\s*\(", s):
        hints.append(
            "late_conditional_increment: Combinational module combines case-decoded control logic with addition (e.g. wide_vec + flag). "
            "Precompute inc = wide_vec + 1'b1 in parallel with decoding the 1-bit control flag, then select (flag ? inc : wide_vec) with a final 2:1 MUX "
            "(and use parallel one-hot/decoded flag equations) to keep late control signals off the carry chain — cuts delay ~20-30% with equal or lower area."
        )
    narrow_regs = _detect_partial_bit_read_regs(s)
    if "register" in tags and narrow_regs:
        hints.append(
            f"partial_bit_read_registers: Wide register(s) [{', '.join(narrow_regs)}] are only read at 1-2 specific bit positions; "
            "make clean, low-risk incremental changes: compress them to 1-bit sign/flag FFs and replace conditional two's-complement negations with XOR+carry ((x ^ {W{en}}) + en) "
            "while keeping existing counter timing, shift-register semantics, and any partial-reset registers intact (do NOT change iteration counts or turn registered operands into unlatched combinational logic)."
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
            script = (
                f"read_verilog -sv {quoted(Path(path).resolve())}; "
                f"hierarchy -check -top {top}; proc; flatten; opt; check -assert; write_json {quoted(dest)}"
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
