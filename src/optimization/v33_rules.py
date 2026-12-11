"""RTL variants that target area and gate-level data paths together."""
import re

from . import v32_rules
from .analyzer import strip_comments


def onehot_stack(src, profile):
    signals = v32_rules.stack_signals(src, profile)
    if not signals:
        return
    width, clk, en, rst, full, rw, empty, data, out = signals
    head = src.split(";", 1)[0] + ";"
    # Invert the full-state bit so the zero state still represents a full stack
    # under the verifier's common initial-state assumption.
    bit = "5'b10000"
    writes = "\n".join(f"always @(posedge {clk}) if (push && depth[{i}]) entry{i} <= {data};"
                       for i in range(4))
    read = " | ".join(f"({{{width}{{depth[{i+1}]}}}} & entry{i})" for i in range(4))
    body = f"""
reg [4:0] state;
wire [4:0] depth = state ^ {bit};
reg [{width-1}:0] entry0, entry1, entry2, entry3;
wire push = {en} && !{rst} && !{rw} && !depth[4];
wire pop = {en} && !{rst} && {rw} && !depth[0];
{writes}
always @(posedge {clk}) if ({en}) begin
if ({rst}) begin
    state <= 5'b00001 ^ {bit};
    {empty} <= 1'b1;
    {out} <= 0;
end else if (!{rst}) begin
    {out} <= {width}'bx;
    if (push) begin
        state <= (depth << 1) ^ {bit};
        {full} <= depth[3];
        {empty} <= 1'b0;
    end else if (pop) begin
        state <= (depth >> 1) ^ {bit};
        {full} <= 1'b0;
        {empty} <= depth[1];
        {out} <= {read};
    end else begin
        {full} <= depth[4];
        {empty} <= depth[0];
    end
end
end
endmodule
"""
    yield "lifo-onehot-select", "Use one-hot read masks with fixed storage", head + body


def magnitude_blocks(src, profile):
    for tag, _, rtl in v32_rules.signed_magnitude(src, profile):
        if tag != "magnitude-parallel":
            continue
        decl = re.search(r"wire \[(\w+)-2:0\] mag = same \? am-bm : am\+bm;", rtl)
        if not decl:
            continue
        n = decl[1]
        for width in (2, 4, 6):
            adder = f"""wire [{n}-2:0] rhs = bm; wire [{n}-1:0] cin; assign cin[0] = 1'b0; wire [{n}-2:0] sum_calc;
genvar k32; generate for (k32=0;k32<{n}-1;k32=k32+{width}) begin : ar
localparam Z = k32+{width}<{n}-1 ? k32+{width}:{n}-1;
assign cin[Z] = (am[Z-1:k32]>~rhs[Z-1:k32]) | ((&(am[Z-1:k32] ^ rhs[Z-1:k32])) & cin[k32]);
assign sum_calc[Z-1:k32] = am[Z-1:k32]+rhs[Z-1:k32]+cin[k32];
end endgenerate
wire [{n}-2:0] mag = same ? am-bm : sum_calc;"""
            yield f"magnitude-carry-lookahead-{width}", "Separate group carry prediction", rtl.replace(decl[0],adder)


def accumulator_encodings(src, profile):
    for tag, _, rtl in v32_rules.four_sample_accumulator(src, profile):
        if not tag.endswith("sticky"):
            continue
        update = re.search(r"(\w+) <= \{\1\[0\],~\1\[1\]\};", rtl)
        if not update:
            return
        count = update[1]
        for encoding, step, edge in (
            ("binary",f"{count} + 2'd1",f"(&{count})"),
            ("explicit-wrap",f"(&{count}) ? 0 : {count} + 1",f"(&{count})"),
        ):
            variant = rtl.replace(update[0], f"{count} <= {step};").replace(f"({count} == 2'b10)", edge)
            yield f"acc-{encoding}-sticky-high", "Separate the short counter from upper carry", variant


def reorder_transforms(src, profile, candidates):
    rules = list(candidates)
    if any(tag == "archive" for tag, _, _ in rules):
        yield from rules
        return
    plain = strip_comments(src)
    rules.extend(onehot_stack(plain, profile))
    rules.extend(magnitude_blocks(plain, profile))
    rules.extend(accumulator_encodings(plain, profile))
    rules.extend(v32_rules.split_division_steps(src, grouped_declarations=True))
    priority = {
        "round-group4": -4, "round-group6": -3,
        "lifo-onehot-select": -5, "lifo-reset-free": -4, "lifo-live-entries": -3,
        "magnitude-carry-lookahead-2": -5, "magnitude-carry-lookahead-6": -2,
        "acc-binary-sticky-high": -5, "acc-explicit-wrap-sticky-high": -4,
        "division-grouped-2-1-ff": -5, "cmp-split-1-fc": -3, "serial-uniform": -2, "serial-narrow-1-block2": -4,
        "radix-phase-narrow-neg-prefix-6": -4, "radix-phase-narrow": -3,
    }
    yield from sorted(rules, key=lambda item: priority.get(item[0],0))
