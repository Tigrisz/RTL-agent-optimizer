"""Targeted rewrites for specific RTL idioms, checked against the original by B."""
import re

from .analyzer import strip_comments


def emit(tag, description, before, after):
    if before != after:
        yield tag, description, after


def stack_clear(src):
    """A stack write initializes its entry before it is exposed by a pop."""
    clear_loop = re.search(
        r"\bfor\s*\([^;\n]+;[^;\n]+;[^)\n]+\)\s*begin\s*"
        r"(\w+)\[\w+\]\s*=\s*0;\s*end",
        src,
    )
    if not clear_loop:
        return
    memory = clear_loop[1]
    assignment = rf"\b{memory}\[\w+\]\s*"
    if not re.search(r"=\s*" + assignment + r";", src):
        return
    without_reset = src[:clear_loop.start()] + src[clear_loop.end():]
    without_clear = re.sub(assignment + r"=\s*(?:\d+'[hbd]0|0);", "", without_reset)
    yield from emit("lifo-live-entries", "Store only written, live stack words", src, without_clear)
    yield from emit("lifo-reset-free", "Eliminate clearing on stack reset", src, without_reset)


def accumulator(src):
    """Simplify the carry path and terminal-event logic in a wraparound accumulator."""
    counter = re.search(
        r"else if\((\w+)\)\s*begin\s*(\w+)\s*<=\s*0;\s*end\s*"
        r"else if\((\w+)\)\s*begin\s*\2\s*<=\s*\2\s*\+\s*1;\s*end",
        src,
    )
    step = re.search(
        r"else if\s*\((\w+)\s*&&\s*(\w+)\s*==\s*0\)\s*begin\s*"
        r"(\w+)\s*<=\s*(\w+);\s*end\s*else if\s*\(\1\)\s*begin\s*\3\s*<=\s*\3\s*\+\s*\4;\s*end",
        src,
    )
    if not counter or not step or counter[2] != step[2]:
        return
    event, count, enable = counter.groups()
    _, _, acc, data = step.groups()
    next_count = f"else if ({enable}) begin {count} <= {count} + 1'b1; end"
    base = src[:counter.start()] + next_count + src[counter.end():]
    for mode in ("wrap", "carry-in", "zero-old"):
        code = base
        if mode == "zero-old":
            code = re.sub(
                step.re,
                lambda m: f"else if ({m[1]}) begin {m[3]} <= "
                          f"(({m[2]} == 0) ? 0 : {m[3]}) + {m[4]}; end",
                code,
            )
        elif mode == "carry-in":
            count_decl = re.search(rf"\breg\s+\[(\d+)\s*:\s*0\]\s*{count};", src)
            if count_decl and count_decl[1] == "1":
                code = code.replace(
                    f"{count} <= {count} + 1'b1;",
                    f"{count} <= {{{count}[1] ^ {count}[0], ~{count}[0]}};",
                )
                code = re.sub(
                    rf"else if\({event}\)\s*begin\s*(\w+) <= 1;\s*end\s*else begin\s*\1 <= 0;\s*end",
                    lambda m: f"else begin {m[1]} <= {event}; end",
                    code,
                )
        yield from emit(f"acc-{mode}", "Fold accumulator terminal state and carry", src, code)


NEGATE = re.compile(
    r"assign\s+(\w+)\s*=\s*(.*?)\?\s*~(\w+)\s*\+\s*1'b1\s*:\s*\3\s*;"
)


def conditional_negation(src, p):
    """Implement conditional two's complement as a prefix OR and bit toggles."""
    matches = list(NEGATE.finditer(src))
    if len(matches) < 2 or not p.get("register_bits"):
        return
    for mask in (2**len(matches)-1, 2**len(matches)-2, 2**(len(matches)-1)):
        span = src
        for index, m in reversed(list(enumerate(matches))):
            if not mask & (1 << index):
                continue
            dest, cond, value = m.groups()
            width = re.search(rf"\[(\d+)\s*:\s*0\][^;\n]*\b{dest}\b", src)
            if not width:
                continue
            top = int(width[1])
            bits = [f"assign {dest}[0] = {value}[0];"]
            bits.extend(
                f"assign {dest}[{i}] = {value}[{i}] ^ (({cond}) & (|{value}[{i-1}:0]));"
                for i in range(1, top+1)
            )
            span = span[:m.start()] + "\n    ".join(bits) + span[m.end():]
        yield from emit(f"neg-prefix-{mask:x}", "Factor conditional negation into a prefix and toggles", src, span)


def divider_phase(src):
    """Try storing just the wrapping low bits plus a separately observed busy flag."""
    terminal = re.search(r"if\s*\((\w+)\[(\d+)\]\)\s*begin", src)
    if not terminal:
        return
    count, high = terminal[1], int(terminal[2])
    reg = re.search(rf"reg\s+\[{high}:0\]\s+{count};\s*reg\s+(\w+)\s*;", src)
    if not reg or high < 2:
        return
    busy = reg[1]
    if not re.search(rf"{count}\s*<=\s*1;\s*{busy}\s*<=\s*1'b1;", src):
        return
    code = src[:reg.start()] + f"reg [{high-1}:0] {count};\n    reg {busy};" + src[reg.end():]
    code = code.replace(f"{count}[{high}]", f"({busy} && ({count} == 0))")
    yield from emit("radix-phase", "Store the terminal cycle as busy with wrapped count", src, code)


def generate(src, profile):
    clean = strip_comments(src)
    yield from shifter(clean, profile)
    yield from round_increment(clean)
    yield from signed_magnitude(clean, profile)
    yield from split_division_steps(clean)
    yield from thermometer_stack(clean, profile)
    yield from stack_clear(clean)
    yield from four_sample_accumulator(clean, profile)
    yield from accumulator(clean)
    for tag, label, code in divider_phase(clean):
        for narrowed in narrow_divisor(code):
            for neg, hint, rewrite in conditional_negation(narrowed, profile):
                yield f"{tag}-narrow-{neg}", hint, rewrite
            yield f"{tag}-narrow", "Store only the divisor low bits", narrowed
        for neg, hint, rewrite in conditional_negation(code, profile):
            yield f"{tag}-{neg}", f"{label}; {hint}", rewrite
        yield tag, label, code
    yield from conditional_negation(clean, profile)


def signed_magnitude(src, profile):
    """Preserve the original tie/sign rule while exploring magnitude datapaths."""
    pattern = re.search(
        r"if\s*\(\s*(\w+)\[(\w+)-1\]\s*==\s*(\w+)\[\2-1\]\s*\)\s*begin\s*"
        r"(\w+)\[\2-2:0\]\s*=\s*\1\[\2-2:0\]\s*-\s*\3\[\2-2:0\];",
        src,
    )
    if not pattern:
        return
    a, width, b, _ = pattern.groups()
    outputs = [k for k,v in profile["ports"].items() if v["direction"] == "output"]
    if len(outputs) != 1:
        return
    out = outputs[0]
    head = src.split(";", 1)[0] + ";"
    core = f"""
wire [{width}-2:0] am = {a}[{width}-2:0], bm = {b}[{width}-2:0];
wire sa = {a}[{width}-1], sb = {b}[{width}-1];
wire same = (sa == sb), gt = (am > bm);
"""
    for mode in ("parallel-blocks", "parallel-offset", "parallel", "shared", "carry-borrow", "shared-gt"):
        decl = f"wire [{width}-2:0] mag = same ? am-bm : am+bm;"
        sign = "same ? sa : ((gt ? sa : sb) & (|mag))"
        if mode in ("shared","shared-gt"):
            decl = f"wire [{width}-2:0] mag = am + (bm ^ {{{width}-1{{same}}}}) + same;"
        if mode == "carry-borrow":
            decl = f"""wire [{width}-1:0] diff = {{1'b0,am}} + {{1'b0,~bm}} + 1'b1;
wire [{width}-2:0] mag = same ? diff[{width}-2:0] : am+bm;
wire strict_diff = diff[{width}-1] & (|diff[{width}-2:0]);"""
            sign = "same ? sa : ((strict_diff ? sa : sb) & (|mag))"
        if mode == "shared-gt":
            sign = "same ? sa : ((sa ^ ~gt) & (|mag))"
        if mode.startswith("parallel-"):
            offset = "+1" if mode == "parallel-offset" else ""
            decl = f"""
localparam M = {width}-1;
localparam K = M >= 5 ? M*2/5{offset} : 1;
wire [M-1:0] sum_calc;
wire [M:0] carries;
assign carries[0] = 0;
genvar v32_slice;
generate for (v32_slice=0; v32_slice<M; v32_slice=v32_slice+K) begin : v32_mag
    localparam H = v32_slice+K < M ? v32_slice+K : M;
    assign {{carries[H],sum_calc[H-1:v32_slice]}} =
        am[H-1:v32_slice] + bm[H-1:v32_slice] + carries[v32_slice];
end endgenerate
wire [M-1:0] mag = same ? am-bm : sum_calc;
"""
        yield f"magnitude-{mode}", "Share magnitude arithmetic and factor sign", (
            f"{head}\n{core}\n{decl}\nassign {out} = {{{sign}, mag}};\nendmodule"
        )


def shifter(src, p):
    """Collapse a uniform bank of structural muxes into vector shifts."""
    muxes = re.findall(r"\.sel\((\w+)\[(\d+)\]\),\.out\((\w+)\[(\d+)\]\)", src)
    if len(muxes) < 4:
        return
    selector = muxes[0][0]
    if any(m[0] != selector for m in muxes):
        return
    width = p["ports"][selector]["width"]
    out = next((n for n,info in p["ports"].items() if info["direction"] == "output"), None)
    if not out:
        return
    data = next((n for n,info in p["ports"].items() if info["direction"] == "input"
                 and n != selector and info["width"] == p["ports"][out]["width"]), None)
    if not data or 2**width != p["ports"][data]["width"]:
        return
    head = re.split(r"\bwire\b", src.split("endmodule",1)[0], maxsplit=1)[0]
    if "assign" in head or ".sel(" in head:
        return
    for order in (None, tuple(range(width)), tuple(reversed(range(width)))):
        if order is None:
            expression = f"{data} >> {selector}"
        else:
            expression = data
            for i in order:
                expression = f"({selector}[{i}] ? {expression} >> {1<<i} : {expression})"
        suffix = "variable" if order is None else "".join(str(i) for i in order)
        yield f"shift-{suffix}", "Reconstruct staged right shifter", (
            f"{head}\nassign {out} = {expression};\nendmodule"
        )


def round_increment(src):
    """Change the increment implementation while retaining the original mode decode."""
    m = re.search(r"assign\s+(\w+)\s*=\s*(\w+)\s*\+\s*(\w+)\s*;", src)
    if not m or "round" not in m[3]:
        return
    dest, value, inc = m.groups()
    decl = re.search(rf"\[([^\n:]+):0\]\s*{dest}\b", src)
    if not decl:
        return
    for mode in ("prefix", "group3", "group4", "group6"):
        width = decl[1]
        chunk = int(mode[5:]) if mode.startswith("group") else 1
        logic = f"""assign {dest}[0] = {value}[0] ^ {inc};
genvar v32_i;
generate for (v32_i=1; v32_i<={width}; v32_i=v32_i+{chunk}) begin : v32_inc
    localparam V32_HI = v32_i+{chunk}-1 < {width} ? v32_i+{chunk}-1 : {width};
    wire carry = {inc} & (&{value}[v32_i-1:0]);
    assign {dest}[V32_HI:v32_i] = {value}[V32_HI:v32_i] + carry;
end endgenerate"""
        yield f"round-{mode}", "Split rounding increment into blocks", (
            src[:m.start()] + logic + src[m.end():]
        )


def stack_signals(src, p):
    """Identify the supported four-entry stack and its control ports."""
    memory = re.search(r"reg\s+\[(\d+):0\]\s+(\w+)\[0:(\d+)\];", src)
    if not memory or int(memory[3]) != 3 or not list(stack_clear(src)):
        return
    update = re.search(r"always\s*@\s*\(\s*posedge\s+(\w+)\s*\).*?"
                       r"if\s*\(\s*(\w+)\s*==\s*0\s*\).*?"
                       r"if\s*\(\s*(\w+)\s*==\s*1\s*\)", src, re.S)
    rules = re.search(r"if\s*\((\w+)\s*==\s*1'b0\s*&&\s*(\w+)\s*==\s*1'b0\)"
                      r".*?else if\s*\((\w+)\s*==\s*1'b0\s*&&\s*\2\s*==\s*1'b1\)", src, re.S)
    access = re.search(rf"\b{memory[2]}\[\w+\]\s*=\s*([A-Za-z_]\w*);"
                       rf".*?\b(\w+)\s*=\s*{memory[2]}\[\w+\];", src, re.S)
    if not (update and rules and access and p.get("ports")):
        return
    clk, enable, reset = update.groups()
    full, rw, empty = rules.groups()
    data, out = access.groups()
    if not all(name in p["ports"] for name in (clk, enable, reset, full, rw, empty, data, out)):
        return
    return int(memory[1])+1, clk, enable, reset, full, rw, empty, data, out


def thermometer_stack(src, p):
    """Store the most recently written entry at the head of a shift stack."""
    signals = stack_signals(src, p)
    if not signals:
        return
    width, clk, enable, reset, full, rw, empty, data, out = signals
    # A zero vacancy mask represents the original zero stack pointer.
    top_bit = width-1
    head = src.split(";", 1)[0] + ";"
    body = f"""
reg [3:0] vacant;
reg [{top_bit}:0] entry0, entry1, entry2, entry3;
wire push = {enable} && !{reset} && !{rw} && vacant[0];
wire pop = {enable} && !{reset} && {rw} && !vacant[3];

always @(posedge {clk}) begin
    if (push) begin
        entry0 <= {data};
        entry1 <= entry0;
        entry2 <= entry1;
        entry3 <= entry2;
    end else if (pop) begin
        entry0 <= entry1;
        entry1 <= entry2;
        entry2 <= entry3;
    end
end

always @(posedge {clk}) if ({enable}) begin
    if ({reset}) begin
        vacant <= 4'b1111;
        {empty} <= 1;
        {out} <= 0;
    end else if (!{reset}) begin
        {out} <= {top_bit+1}'bx;
        if (push) begin
            vacant <= {{1'b0,vacant[3:1]}};
            {full} <= !vacant[1];
            {empty} <= 0;
        end else if (pop) begin
            vacant <= {{vacant[2:0],1'b1}};
            {full} <= 0;
            {empty} <= vacant[2];
            {out} <= entry0;
        end else begin
            {full} <= !vacant[0];
            {empty} <= vacant[3];
        end
    end
end
endmodule
"""
    yield "lifo-thermometer", "Use shift storage and thermometer occupancy", head + body


def four_sample_accumulator(src, p):
    """Track a four-sample accumulation with a Johnson counter and two carry bits."""
    counter = re.search(r"assign (\w+)\s*=\s*(\w+)\s*&&\s*\((\w+) == 'd3\);", src)
    clock = re.search(r"always\s*@\s*\(\s*posedge (\w+)\s+or\s+negedge (\w+)\)", src)
    policy = re.search(r"assign (\w+)\s*=\s*!(\w+)\s*\|\s*(\w+);", src)
    if not (counter and clock and policy) or counter[2] != policy[1] or not p.get("ports"):
        return
    if not list(accumulator(src)):
        return
    _, _, count = counter.groups()
    clk, reset = clock.groups()
    ready, valid, incoming = policy.groups()
    ports = p["ports"]
    data = next((k for k,v in ports.items() if v["direction"] == "input" and v["width"] > 1), None)
    out = next((k for k,v in ports.items() if v["direction"] == "output" and v["width"] > 1), None)
    if not (data and out) or ports[out]["width"] != ports[data]["width"]+2:
        return
    width = ports[data]["width"]
    if not re.search(rf"\breg\s+\[1:0\]\s*{count};", src):
        return
    head = src.split(";",1)[0] + ";"
    for sticky in (True, False):
        high = "|" if sticky else "^"
        body = f"""
reg [1:0] {count};
wire {ready} = !{valid} | {incoming};
wire first = ({count} == 0);
wire [{width}:0] sum_ext = {{1'b0, {out}[{width-1}:0]}} + {{1'b0, {data}}};

always @(posedge {clk} or negedge {reset}) begin
    if (!{reset}) begin
        {count} <= 0;
        {valid} <= 0;
    end else begin
        if ({ready}) {count} <= {{{count}[0],~{count}[1]}};
        {valid} <= {ready} & ({count} == 2'b10);
    end
end

always @(posedge {clk} or negedge {reset}) begin
    if (!{reset}) {out} <= 0;
    else if ({ready}) begin
        {out}[{width-1}:0] <= first ? {data} : sum_ext[{width-1}:0];
        if (first) {out}[{width+1}:{width}] <= 0;
        else begin
            {out}[{width}] <= {out}[{width}] ^ sum_ext[{width}];
            {out}[{width+1}] <= {out}[{width+1}] {high} ({out}[{width}] & sum_ext[{width}]);
        end
    end
end
endmodule
"""
        yield "acc-johnson-"+("sticky" if sticky else "toggle"), "Use a two-bit upper carry stage", head + body


def narrow_divisor(src):
    """The high bit of the divisor never changes the selected result on zero."""
    m = re.search(r"reg\s+\[(\d+)\s*:\s*0\]\s+(\w+);\s*\n", src)
    pat = re.compile(r"(\w+)\s*<=\s*(.*?)\?\s*\{1'b1,\s*(\w+)\}\s*:\s*"
                     r"~\{1'b0,\s*\3\}\s*\+\s*1'b1\s*;")
    term = pat.search(src)
    if not term:
        return
    neg, cond, value = term.groups()
    decl = re.search(rf"reg\s+\[(\d+)\s*:\s*0\]\s+{neg};", src)
    usage = re.search(rf"(\{{1'b0,\s*\w+\}}\s*\+\s*){neg};", src)
    if not decl or not usage:
        return
    width = int(decl[1])
    changed = src[:term.start()] + f"{neg} <= ({cond}) ? {value} : -{value};" + src[term.end():]
    changed = changed.replace(decl[0], f"reg [{width-1}:0] {neg};")
    changed = changed.replace(usage[0], usage[1] + f"{{1'b1, {neg}}};")
    yield changed


def block_partial_sums(src, block):
    """Replace local full-width adders in generated RTL with short adders."""
    signals = list(re.finditer(
        r"^    (sum_0_\d+) <= \{1'b0,(\w+)\[(.*?)\]\} \+ \{1'b0,(\w+)\[(.*?)\]\};",
        src, re.M,
    ))
    blocks = []
    code = src
    for index, m in reversed(list(enumerate(signals))):
        dest, a, bits_a, b, bits_b = m.groups()
        width = re.search(rf"reg \[(.*):0\] {dest};", src)[1]
        prefix = f"local_{index}"
        blocks.append(f"""
localparam {prefix}_width = {width};
wire [{prefix}_width-1:0] {prefix}_a = {a}[{bits_a}], {prefix}_b = {b}[{bits_b}];
wire [{prefix}_width:0] {prefix}_sum, {prefix}_carry;
assign {prefix}_carry[0] = 0;
assign {prefix}_sum[{prefix}_width] = {prefix}_carry[{prefix}_width];
genvar {prefix}_i;
generate for ({prefix}_i=0; {prefix}_i<{prefix}_width; {prefix}_i={prefix}_i+{block}) begin : {prefix}_blocks
    localparam H = {prefix}_i+{block} < {prefix}_width ? {prefix}_i+{block} : {prefix}_width;
    assign {{{prefix}_carry[H], {prefix}_sum[H-1:{prefix}_i]}} =
        {prefix}_a[H-1:{prefix}_i] + {prefix}_b[H-1:{prefix}_i] + {prefix}_carry[{prefix}_i];
end endgenerate
""")
        code = code[:m.start()] + f"    {dest} <= {prefix}_sum;" + code[m.end():]
    return code.replace("always @(posedge", "".join(blocks) + "\nalways @(posedge", 1) if blocks else src


def split_division_steps(src, *, grouped_declarations=False):
    """Share per-chunk propagate terms between strict compare and modular subtract."""
    from .compare_chain import CMP

    comparisons = list(CMP.finditer(src))
    if len(comparisons) < 4 or len({(m[2], m[3]) for m in comparisons}) != 1:
        return
    width = int(comparisons[0][2])-1
    if not 4 <= width <= 32:
        return

    # Each step is an independent rewrite. Keep the original high-bit
    # decision, quotient assignment, remainder widths, and zero handling.
    full = (1 << len(comparisons))-1
    head = (1 << (len(comparisons)//4))-1
    alternate = sum(1 << i for i in range(1,len(comparisons),2))
    plans = ((width//2, 2, full ^ head), (2, 1, full),
             (width//2, 2, alternate), (width//2, 2, full))
    if grouped_declarations:
        other_alternate = full ^ alternate
        plans = ((2, 1, full), (width//2, 2, other_alternate), (2, 3, other_alternate))
    for compare_block, sub_block, mask in plans:
        spans = []
        prefix = []
        for i, hit in enumerate(comparisons):
            if not (mask & (1 << i)):
                continue
            flag, _, divisor, value = hit.groups()
            residue = re.search(
                rf"^([ \t]*assign \w+\s*=\s*)\(\({flag}\)\s*\?\s*[^;\n]*"
                rf"\s*:\s*\({value}\[{width-1}:0\]\)\);", src, re.M,
            )
            if not residue:
                continue
            name = f"v32_step_{i}"
            decl = [
                f"wire [{width}:0] {name}_gt, {name}_borrow;",
                f"wire [{width-1}:0] {name}_diff;",
                f"wire [{width-1}:0] {name}_prop = ~({value}[{width-1}:0] ^ {divisor});",
                f"assign {name}_gt[0] = 0;",
                f"assign {name}_borrow[0] = 0;",
            ]
            for lo in range(0,width,compare_block):
                hi = min(width,lo+compare_block)
                bits = f"[{hi-1}:{lo}]"
                decl.append(f"assign {name}_gt[{hi}] = ({value}{bits} > {divisor}{bits})"
                            f" | ((&{name}_prop{bits}) & {name}_gt[{lo}]);")
            for lo in range(0,width,sub_block):
                hi = min(width,lo+sub_block)
                bits = f"[{hi-1}:{lo}]"
                decl.extend([
                    f"assign {name}_borrow[{hi}] = ({value}{bits} < {divisor}{bits})"
                    f" | ((&{name}_prop{bits}) & {name}_borrow[{lo}]);",
                    f"assign {name}_diff{bits} = {value}{bits} - {divisor}{bits} - {name}_borrow[{lo}];",
                ])
            flag_assign = f"assign {flag} = {value}[{width}] | {name}_gt[{width}];"
            if grouped_declarations:
                prefix.insert(0,"\n".join(decl))
                spans.append((hit.start(),hit.end(),flag_assign))
            else:
                spans.append((hit.start(),hit.end(),"\n    ".join([*decl, flag_assign])))
            spans.append((residue.start(),residue.end(),
                          f"{residue[1]}{flag} ? {name}_diff : {value}[{width-1}:0];"))
        code = src
        for lo,hi,replacement in sorted(spans,reverse=True):
            code = code[:lo]+replacement+code[hi:]
        family = "division-slices"
        if grouped_declarations and prefix:
            # Preserve the source's original top-level declarations. Emit the
            # grouped per-stage arithmetic just before the first assignment.
            at = code.index("assign ")
            code = code[:at]+"\n".join(prefix)+"\n"+code[at:]
            family = "division-grouped"
        yield from emit(f"{family}-{compare_block}-{sub_block}-{mask:x}",
                        "Split comparison and share subtraction propagate", src, code)
