"""Area and timing alternatives for recognisable arithmetic and storage patterns."""

import re

from . import pipeline, v31_engine, v32_rules, v33_rules
from .analyzer import strip_comments


def decoded_shifts(src, profile):
    """Share decoded shift controls across all bits of a small shifter."""
    compact = next(v32_rules.shifter(src, profile), None)
    if not compact:
        return
    head, statement = compact[2].rsplit("assign ", 1)
    out, data, ctrl = re.match(r"(\w+) = (\w+) >> (\w+);", statement).groups()
    bits = profile["ports"][ctrl]["width"]
    size = profile["ports"][data]["width"]
    if bits > 4:
        return

    groups = [(tuple(range(bits)), ())]
    groups.extend((tuple(i for i in range(bits) if i != bit), (bit,)) for bit in range(bits))
    for decoded, remaining in groups:
        variants = (False, True) if remaining else (False,)
        for first in variants:
            signal = data
            lines = [head]
            if first:
                bit = remaining[0]
                lines.append(f"wire [{size-1}:0] muxed = {ctrl}[{bit}] ? {data} >> {1 << bit} : {data};")
                signal = "muxed"
            choices = []
            select = "{" + ",".join(f"{ctrl}[{n}]" for n in reversed(decoded)) + "}"
            for code in range(1 << len(decoded)):
                amount = sum((1 << bit) for i, bit in enumerate(decoded) if code & (1 << i))
                name = f"shift_sel_{code}"
                lines.append(f"wire {name} = {select} == {len(decoded)}'d{code};")
                choices.append(f"({{{size}{{{name}}}}} & ({signal} >> {amount}))")
            lines.append(f"wire [{size-1}:0] merged = {' | '.join(choices)};")
            expr = "merged"
            if remaining and not first:
                bit = remaining[0]
                expr = f"{ctrl}[{bit}] ? (merged >> {1 << bit}) : merged"
            lines.extend([f"assign {out} = {expr};", "endmodule"])
            key = "".join(map(str, decoded))
            yield f"shift-decode-{key}-{int(first)}", "Decode shift choices once for the bus", "\n".join(lines)


def accumulator_paths(src, profile):
    """Put the group-start selection before the adder or partition its carry."""
    for tag, _, rtl in v33_rules.accumulator_encodings(src, profile):
        if tag != "acc-explicit-wrap-sticky-high":
            continue
        add = re.search(r"wire \[(\d+):0\] sum_ext = \{1'b0, (\w+)\[(\d+):0\]\} \+ \{1'b0, (\w+)\};", rtl)
        width, out, high, data = add.groups()
        width, high = int(width), int(high)
        for split, early in ((3, True), (4, False), (4, True), (5, True), (5, False), (width, True)):
            operand = f"{out}[{high}:0]"
            rhs = f"wire [{high}:0] acc_old = " + (f"first ? 0 : {operand};" if early else f"{operand};")
            if split < width:
                rhs += f"""
wire [{split}:0] low_sum = {{1'b0,acc_old[{split-1}:0]}} + {{1'b0,{data}[{split-1}:0]}};
wire [{width-split}:0] high_sum = {{1'b0,acc_old[{high}:{split}]}} + {{1'b0,{data}[{high}:{split}]}} + low_sum[{split}];
wire [{width}:0] sum_ext = {{high_sum, low_sum[{split-1}:0]}};
"""
            else:
                rhs += f"\nwire [{width}:0] sum_ext = {{1'b0,acc_old}} + {{1'b0,{data}}};"
            code = rtl.replace(add[0], rhs)
            if early:
                code = code.replace(f"first ? {data} : sum_ext[{high}:0]", f"sum_ext[{high}:0]")
            yield f"acc-split-{split}-{int(early)}", "Move group-start masking and shorten carry", code


def stack_banks(src, profile):
    for _, _, rtl in v33_rules.onehot_stack(src, profile):
        signals = v32_rules.stack_signals(src, profile)
        width, clk, en, rst, _, rw, _, _, out = signals
        for group, thermometer in ((False, False), (True, False), (False, True), (True, True)):
            code = rtl.replace(
                "wire [4:0] depth = state ^ 5'b10000;",
                "wire [4:0] depth = state ^ 5'b10000;\n"
                f"wire [{width-1}:0] read_stack;",
            )
            line = re.search(rf"    {out} <= (.*entry3.*);", code)
            if group:
                read = "(depth[1] | depth[2]) ? (depth[1] ? entry0 : entry1) : (depth[3] ? entry2 : entry3)"
            else:
                read = line[1]
            code = code.replace(line[0], "")
            code = code.replace(f"    {out} <= 0;\n", "").replace(f"    {out} <= {width}'bx;\n", "")
            at = code.index("endmodule")
            code = code[:at] + (
                f"assign read_stack = {read};\n"
                f"always @(posedge {clk}) if ({en}) begin\n"
                f"    if ({rst}) {out} <= 0;\n"
                f"    else if (!{rst}) {out} <= ({rw} && !depth[0]) ? read_stack : {width}'bx;\n"
                "end\n"
            ) + code[at:]
            if thermometer:
                code = code.replace("reg [4:0] state;", "reg [3:0] state;")
                code = code.replace(
                    "wire [4:0] depth = state ^ 5'b10000;",
                    "wire [3:0] occupied = ~state;\n"
                    "wire [4:0] depth = {occupied[3], occupied[2:0] & ~occupied[3:1], ~occupied[0]};",
                )
                code = code.replace("5'b00001 ^ 5'b10000", "4'b1111")
                code = code.replace("(depth << 1) ^ 5'b10000", "~{occupied[2:0], 1'b1}")
                code = code.replace("(depth >> 1) ^ 5'b10000", "~{1'b0, occupied[3:1]}")
            yield f"lifo-read-{int(group)}-{int(thermometer)}", "Split the read path from occupancy updates", code


def adder_partitions(src, profile):
    """Try unequal pipeline slices and short local adders."""
    chains = profile.get("valid_chains", [])
    if len(chains) != 1:
        return
    stages = chains[0][2]
    for narrow, block in ((0, 3), (1, 3), (stages-1, 3), (stages-1, 5), (1, 5), (None, 3)):
        for _, label, rtl in pipeline.generate(src, profile, serial=True, narrow=narrow):
            rtl = v31_engine.free_internal_data(rtl)
            yield f"serial-local-{narrow}-{block}", label, v32_rules.block_partial_sums(rtl, block)


GENERATORS = (decoded_shifts, accumulator_paths, stack_banks, adder_partitions)


def generate(src, profile):
    source = strip_comments(src)
    yield from rounding_decode(source)
    yield from parallel_magnitude(source, profile)
    yield from radix_unsigned_subtract(source, profile)
    for generate_family in GENERATORS:
        yield from generate_family(source, profile)


def rounding_decode(src):
    """Factor the rounding selector before comparing increment implementations."""
    block = re.search(
        r"always\s*@\s*\(\*\)\s*begin\s*case\s*\((\w+)\)\s*"
        r"(\w+):\s*case\s*\((\w+)\)\s*2'b00,\s*2'b01:\s*(\w+)\s*=\s*1'b0;"
        r"\s*2'b10:\s*\4\s*=\s*(\w+)\[0\];\s*2'b11:\s*\4\s*=\s*1'b1;"
        r"\s*endcase\s*(\w+):\s*\4\s*=\s*1'b0;\s*(\w+):\s*\4\s*=\s*"
        r"\(\|\s*\3\)\s*&\s*(\w+);\s*(\w+):\s*\4\s*=\s*\(\|\s*\3\)\s*&\s*~\8;"
        r"\s*(\w+):\s*\4\s*=\s*\3\[1\];\s*default:\s*\4\s*=\s*1'bx;\s*endcase\s*end",
        src,
    )
    if not block:
        return
    mode, rne, bits, inc, value, rtz, rdn, sign, rup, rmm = block.groups()
    nearest = f"({bits}[1] & ({bits}[0] | {value}[0]))"
    direct = f"((|{bits}) & ({sign} ? ({mode} == {rdn}) : ({mode} == {rup})))"
    priority = f"(({mode} == {rne}) & {nearest}) | (({mode} == {rmm}) & {bits}[1]) | {direct}"
    legal = " || ".join(f"{mode} == {kind}" for kind in (rne, rtz, rdn, rup, rmm))
    # The bit-level decode uses the declared encoding only when it matches.
    encoding = tuple(re.search(rf"\b{kind}\s*=\s*3'b([01]{{3}})", src) for kind in (rne, rtz, rdn, rup, rmm))
    variants = [("gates", f"({legal}) ? ({priority}) : 1'bx")]
    if all(encoding) and tuple(m[1] for m in encoding) == ("000", "001", "010", "011", "100"):
        factored = (
            f"{mode}[2] ? {bits}[1] : {mode}[1] ? "
            f"((|{bits}) & ({sign} ^ {mode}[0])) : (!{mode}[0] & {nearest})"
        )
        variants.append(("factored", f"({mode} > 3'd4) ? 1'bx : ({factored})"))
    for name, expr in variants:
        code = src[:block.start()] + f"always @* {inc} = {expr};" + src[block.end():]
        yield f"round-decode-{name}", "Share rounding-mode and sticky-bit decoding", code
        for tag, _, variant in v32_rules.round_increment(code):
            if tag in {"round-group3", "round-group4", "round-group6"}:
                yield f"{tag}-{name}", "Factor the round decode and fan out over short blocks", variant


def parallel_magnitude(src, profile):
    for tag, label, rtl in v33_rules.magnitude_blocks(src, profile):
        if not tag.endswith(("-2", "-4", "-6")):
            continue
        decl = re.search(r"wire \[(\w+)-2:0\] mag =", rtl)
        n = decl[1]
        test = "wire sum_nonzero = (am ^ bm) != ((am | bm) << 1);"
        # With a zero sum, each carry equals the OR of the previous pair.
        # Testing that identity removes the adder from the sign path.
        variant = rtl.replace(
            " & (|mag))", " & sum_nonzero)"
        ).replace("wire same =", f"{test}\nwire same =")
        yield tag + "-zerotest", label + " with an independent wrapped-zero test", variant
        for block in (3, 5):
            declare = f"""wire [{n}-2:0] diff_calc;
genvar d34;
generate for (d34=0; d34<{n}-1; d34=d34+{block}) begin : difference_group
    localparam H = d34+{block}<{n}-1 ? d34+{block} : {n}-1;
    wire borrow;
    if (d34==0) assign borrow = 0;
    else assign borrow = am[d34-1:0] < bm[d34-1:0];
    assign diff_calc[H-1:d34] = am[H-1:d34] - bm[H-1:d34] - borrow;
end endgenerate
"""
            result = variant.replace("wire [" + n + "-2:0] mag =", declare + f"wire [{n}-2:0] mag =")
            yield tag + f"-diff{block}", label + " with parallel subtraction and sign", (
                result.replace("same ? am-bm : sum_calc", "same ? diff_calc : sum_calc")
            )


def radix_unsigned_subtract(src, profile):
    """Store the positive divisor and share the final borrow with the shift decision."""
    for _, _, phase in v32_rules.divider_phase(src):
        for narrowed in v32_rules.narrow_divisor(phase):
            expr = re.search(
                r"assign\s+\{(\w+),(\w+)\}\s*=\s*\{1'b0,(\w+)\}\s*\+\s*\{1'b1,\s*(\w+)\};", narrowed,
            )
            if not expr:
                continue
            carry, sub, a, b = expr.groups()
            load = re.search(rf"\b{b}\s*<=\s*\(([^;]+?)\)\s*\?\s*(\w+)\s*:\s*-\2\s*;", narrowed)
            size = re.search(rf"\breg\s+\[(\d+):0\]\s*{b}\s*;", narrowed)
            if not load or not size:
                continue
            width = int(size[1])+1
            condition, data = load.groups()
            src_base = narrowed.replace(load[0], f"{b} <= ({condition}) ? -{data} : {data};")
            for split in (0, 3, 4, 5):
                if split >= width:
                    continue
                low = f"[{split-1}:0]"
                high = f"[{width-1}:{split}]"
                if split:
                    diff = f"""wire borrow_low = {a}{low} < {b}{low};
wire [{width-1}:0] div_diff;
assign div_diff{low} = {a}{low} - {b}{low};
assign div_diff{high} = {a}{high} - {b}{high} - borrow_low;
wire div_borrow = ({a}{high} < {b}{high}) | (({a}{high} == {b}{high}) & borrow_low);"""
                else:
                    diff = f"""wire [{width}:0] div_ext = {{1'b0,{a}}} - {{1'b0,{b}}};
wire [{width-1}:0] div_diff = div_ext[{width-1}:0];
wire div_borrow = div_ext[{width}];"""
                replacement = diff + f"\nassign {carry} = !div_borrow && (|{b});\nassign {sub} = {{1'b0,div_diff}};"
                code = src_base.replace(expr[0], replacement)
                yield f"radix-positive-divisor-{split}", "Retain the positive divisor and share borrow", code
                for tag, _, variant in v32_rules.conditional_negation(code, profile):
                    if tag.endswith("-6"):
                        yield f"radix-positive-divisor-{split}-neg", "Share borrow and factor output sign", variant
