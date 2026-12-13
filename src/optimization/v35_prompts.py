"""Select DeepSeek instructions from RTL and netlist features."""

import re

CMP = re.compile(r"assign\s+(\w+)\s*=\s*\(\((\d+)'\(\$unsigned\((\w+)\)\)\)\s*<\s*\((\w+)\)\)\s*;")


STRATEGIES = {
    "shift": (
        (
            "decode-shift",
            "Implement the two-step one-hot shift architecture, with no variable shifter. Use a vector "
            "conditional shift by two on the middle select bit first. Explicitly decode four mutually "
            "exclusive cases of the high and low select bits. Each case AND-masks that intermediate "
            "vector shifted by a constant amount (0, 1, 4, 5 respectively). OR the four masked vectors. "
            "Drop the old mux tree. Keep zero fill and the top interface.",
        ),
        (
            "factor-shift",
            "Decode the high and middle bits into four shared one-hot masks for shifts by 0, 2, 4, and "
            "6. OR the masked vector terms. Use one vector shift-by-one mux controlled by the low bit, "
            "either before the decode merge or after. Keep exact bit ordering and zero fill.",
        ),
        (
            "late-mux",
            "Put the remaining select late and exploit the output lanes that are necessarily zero. "
            "Choose a structure different from previous trials.",
        ),
    ),
    "round": (
        (
            "group-increment",
            "Edit only the rounded magnitude assignment, leaving the entire original round decoder, the "
            "original exact_zero and sign computations intact. The least significant output bit is bit "
            "zero XOR the original one-bit round flag. From bit 1 upwards use groups of four (last group "
            "truncated at the parameter limit). Each group is the original value slice plus a one-bit "
            "carry computed as the round flag AND a reduction-AND of all original lower magnitude bits. "
            "No ripple carry across groups, no casts of the carry, no new validity guard or mode changes.",
        ),
        (
            "decode-round",
            "Factor round-to-nearest, directed rounding, sticky-bit and sign decisions. Combine the "
            "factored decoder with short local increment groups, comparing area and worst-path delay. "
            "Preserve explicit X in unsupported modes.",
        ),
        (
            "speculate-round",
            "Try a late-enable incrementer: compute local increment or bit-toggle candidates before the "
            "global rounding decision. Balance the group carry fanout and final XOR or mux.",
        ),
    ),
    "signed-magnitude": (
        (
            "two-slice-magnitude",
            "Remove the duplicate branches using one truncated sum, one truncated difference, and one "
            "unsigned magnitude comparison. Split the sum at LOW = two-fifths of the magnitude width "
            "(minimum one). The lower temporary MUST have LOW+1 bits with indices LOW through zero. Add "
            "the two explicitly zero-extended low slices into it. The carry is its bit LOW, NEVER bit "
            "LOW-1. The upper result is the two upper slices plus that carry; concatenate it with only "
            "bits LOW-1 through zero of the lower temporary. Example: low slices all ones plus one must "
            "produce a zero low part and a carry of one. The selected magnitude is difference for equal "
            "signs, sum otherwise. The output sign is exactly A's sign for equal signs even for negative "
            "zero. For different signs only, choose A's sign if its magnitude is strictly greater, "
            "otherwise B's sign, and mask with nonzero selected magnitude. Preserve the complete "
            "original header and parameterized widths.",
        ),
        (
            "split-sign-magnitude",
            "Use a generate loop stepped by TWO bits. For each iteration let the upper exclusive "
            "boundary be min(lower+2, magnitude width); both chunk operands are the full slice between "
            "those boundaries. Build the chunk sum from unsigned x plus y plus carry at the lower "
            "boundary. Independently compute the carry at the upper boundary as (x greater than bitwise "
            "NOT y of the same slice width) OR (reduction AND of x XOR y AND input carry). The initial "
            "carry is zero. Keep the ordinary full-width truncated difference separate and choose it "
            "only on equal signs. The output sign is a TOP-LEVEL conditional: equal signs directly "
            "output A's sign; otherwise choose A's sign when magnitude A>B (B's sign on ties), AND that "
            "sign with nonzero truncated magnitude sum. Equal negative operands MUST produce negative "
            "zero. Never mask that equal-sign branch. Do not derive the group carry from temporary "
            "one-bit sub-sums.",
        ),
        (
            "parallel-sign",
            "Compute the strict magnitude ordering and wrapped-zero test in parallel with arithmetic. If "
            "zero is tested via a carry identity, derive it at the truncated magnitude width. Share "
            "comparison terms only if they shorten the mapped path.",
        ),
        (
            "shared-magnitude",
            "Explore shared add/subtract carry or borrow groups as a distinct architecture. Preserve the "
            "original sign rule for same signs and opposite signs separately.",
        ),
    ),
    "unrolled-compare-subtract": (
        (
            "short-tail-compare",
            "Make a local edit only to the last six strict comparator assignments in the unrolled "
            "compare/subtract chain. Retain the fixed original stage wiring and every remainder "
            "assignment. Each of those six compare results is shifted candidate MSB OR a strict "
            "comparison of its low byte. Decompose that low-byte comparison into a five-bit high group "
            "(bits seven through three) and a three-bit low group (bits two through zero): high "
            "candidate greater than high divisor OR high equal AND low candidate greater than low "
            "divisor. Preserve the first two comparator assignments unchanged. Keep the original "
            "complete source otherwise, including all casts and zero-divisor behavior.",
        ),
        (
            "partition-steps",
            "Leave the initial high-byte remainder and strict comparison untouched. At each subsequent "
            "stage explicitly compute a 9-bit shifted candidate. Use a continuous helper with 9-bit "
            "candidate and 8-bit divisor inputs, a one-bit quotient output, and an eight-bit SELECTED "
            "remainder output. Inside, use four 2-bit groups for strict greater-than, with equality "
            "propagation and initial strict flag zero. Quotient output is candidate bit 8 OR that strict "
            "comparator. Independently generate the modular difference via an eight-bit borrow chain "
            "(bit difference A xor B xor borrow, next borrow if A<B or equal with borrow). The remainder "
            "OUTPUT MUST be the mux of difference when quotient is one, otherwise unchanged candidate "
            "low byte. A helper that returns the raw difference is incorrect. Preserve all leading "
            "quotient bits, exact truncation and the output zero-divisor mux. Use bit selects only on "
            "declared nets.",
        ),
        (
            "shared-compare",
            "Keep the existing datapath and remainder assignments exactly, changing only the strict "
            "comparison cone for the last four or six repeated steps. For those stages decide high carry "
            "bit OR high nibble greater OR (high nibble equal AND low nibble greater). Keep the others "
            "identical. No non-strict comparisons or division operator; preserve every existing width "
            "and remainder mux.",
        ),
        (
            "speculate-steps",
            "Parallelize part of a slow compare/subtract chain, for example by speculating the last pair "
            "of steps. Derive both paths with the exact strict compare, truncation, and quotient order. "
            "This finite recurrence is not interchangeable with mathematical division.",
        ),
    ),
    "batch-accumulator": (
        (
            "segmented-accumulator",
            "Retain the original ready expression, wrapping 2-bit count, terminal valid pulse, async "
            "reset, and first-sample load. Remove the unused duplicate accumulator. For the 8-bit sum, "
            "add low nibbles into a 5-bit temporary, then high nibbles plus its carry into a second "
            "5-bit temporary. The upper two accumulator bits clear on the first sample. On later "
            "accepted samples bit 8 XORs the carry out of the high nibble, and bit 9 ORs (old bit 8 AND "
            "that carry). Bit 9 cannot overflow within four 8-bit samples. Keep the first-sample mux "
            "after the add. Keep original deassertion of valid even on a stalled cycle.",
        ),
        (
            "fold-control",
            "Look for redundant terminal-state conditions and counter logic. Explore a compact phase "
            "encoding or replace the redundant wrap decision. Keep the exact sample sequencing, "
            "registered output, and valid deassertion.",
        ),
        (
            "speculate-accumulator",
            "Try a short carry-select or carry-lookahead accumulation while preserving first-load and "
            "every stall/bubble. Use a different partition from previous trials.",
        ),
    ),
    "stack": (
        (
            "stack-live-storage",
            "Make only one local edit to the original stack: remove the reset loop that clears storage "
            "entries, leaving pointer, flags, and dataOut reset assignments untouched. Do not change the "
            "pointer implementation, clock condition, push/pop logic or remaining assignments. Reset "
            "sets the pointer to empty, so an entry becomes observable after explicit write. Preserve "
            "the deliberate X and original blocking-assignment order. Return the complete original "
            "module with this edit.",
        ),
        (
            "onehot-stack",
            "For the four-entry LIFO, decoded depth is the five-bit state XOR CONSTANT binary 10000. "
            "Stored zero decodes as full 10000; on enabled reset STORE binary 10001, which decodes as "
            "empty 00001. Use no initial statement. Shifts operate on decoded depth; when writing the "
            "new state XOR each shifted word with the same CONSTANT binary 10000 again. Enabled "
            "non-reset push shifts left, writes only the bank whose old depth bit 0..3 is set, sets FULL "
            "from old depth bit 3 and clears EMPTY. Enabled non-reset pop shifts right, clears FULL and "
            "sets EMPTY from old depth bit 1. On enabled non-reset with neither operation, assign FULL "
            "from old depth bit 4 and EMPTY from bit 0. Reset sets EMPTY, and FULL holds. Disabled holds "
            "everything. Use four individual storage registers with fixed write enables; read the old "
            "stack top using an OR of four separately masked bank values (depth bits 1..4). In a "
            "separate enabled clocked block, reset sets dataOut zero, otherwise pop selects the read "
            "value, otherwise explicitly output width-wide X. No indexed memory, no dynamic bit stacks, "
            "and no modification to ports.",
        ),
        (
            "split-stack-read",
            "Keep the original binary pointer encoding and its initial full behavior. Replace memory by "
            "four fixed registers, write only the selected physical address (old pointer minus one) on "
            "push. Read the pre-update pointer using a shared mask/OR. Preserve enabled reset clearing "
            "of those registers if needed. Keep FULL's hold on reset and dataOut X on all enabled "
            "non-pop, non-reset cycles. Try avoiding the address adder in write decode by directly "
            "comparing the old pointer to each successor address.",
        ),
        ("stack-depth", "Try a different compact occupancy representation or simplify indexed storage. Simulate full, empty, disabled and reset transitions by hand while keeping every output cycle.",
        ),
    ),
    "pipelined-sum": (
        (
            "compact-operand-pipeline",
            "Do a local retiming that preserves the complete original valid chain, output slice delay "
            "chain, all result slice declaration widths (keep each at STG_WIDTH bits), carry register "
            "widths (one bit), reset and hold behavior. Leave the first slice unchanged. For upper slice "
            "2 replace its two operand delay registers with ONE unsigned extended sum register, computed "
            "from the original two slice wires. For upper slices 3 and 4 do the same across their "
            "original two and three register stages. These new sum registers must use STG_WIDTH+1 bits "
            "at every delay stage, whereas all output sum slices stay exactly STG_WIDTH bits. At each "
            "historical stage replace operand_a plus operand_b plus previous carry by the delayed "
            "extended sum plus previous carry, assigned into the original carry-and-output-slice "
            "concatenation. Keep original slices and data/enable cycles. Do not add pipeline stages, "
            "alter original output widths, or change the result concatenation.",
        ),
        (
            "partial-sums",
            "Remove the original datapath completely. Use individually named registers and exactly four "
            "clock edges from input through output. Stage 1 unconditionally stores four independent "
            "extended partial sums S0,S1,S2,S3. Stage 2 unconditionally stores one joined word: upper "
            "portion is S1 incremented by S0 carry (including S1 carry), lower portion is S0 with its "
            "carry removed. Stage 2 merely delays S2 and S3; it MUST NOT adjust them yet. Stage 3 "
            "unconditionally stores a larger joined word: delayed S2 plus the sole carry bit of the "
            "stage-2 joined word, concatenated with the rest of the stage-2 word; stage 3 merely delays "
            "S3. Stage 4 directly registers the concatenation of (delayed S3 plus carry of stage-3 word) "
            "and the lower stage-3 word stripped of its carry. Stage 4 register IS the output and must "
            "hold when third delayed i_en is false; no extra result stage. All intermediate sums include "
            "one extra bit, concatenations preserve it only at the top. Shift the valid chain on every "
            "clock; reset the chain/output only. Use explicit fixed count of four slices derived from "
            "DATA_WIDTH. Do not use arrays and do not gate early stages. Follow the listed stage "
            "recurrence exactly.",
        ),
        (
            "retime-sums",
            "Use a minimal two-half speculative sum pipeline to reduce register area. Stage 1 "
            "unconditionally computes and registers two separate extended half-width sums. Stage 2 "
            "unconditionally merges the halves, adding the low half's carry to the extended high half "
            "and concatenating the low half without its carry. Stage 3 unconditionally delays this full "
            "sum one cycle. Stage 4 registers that data as the output when the third delayed input valid "
            "is true, otherwise holds it. The output-valid shift is still four clock edges. Reset final "
            "data and valid only. Make the exact listed four register stages with no extra edge, no "
            "memory arrays, and preserve all port/parameter declarations.",
        ),
        (
            "balanced-sums",
            "Consider a different merge tree or register placement. Reduce total live register bits, but "
            "preserve the exact output on invalid cycles as well as during transactions.",
        ),
    ),
    "iterative-arithmetic": (
        (
            "divider-borrow",
            "Make only these changes. One: change NEG_DIVISOR to an 8-bit stored POSITIVE magnitude on "
            "launch: signed negative input gets the 8-bit negation of divisor, otherwise store divisor; "
            "this register remains unreset. Leave dividend_save AND divisor_save identical to the "
            "original raw sampled inputs. Two: replace the combined add with a nibble-split "
            "remainder-minus-stored-magnitude, with low borrow into upper subtraction; CO is (high "
            "greater OR high equal and no low borrow) AND nonzero STORED MAGNITUDE (never use "
            "divisor_save for this test). Keep the original sub_result and mux_result 9 bits, "
            "zero-extend the difference. Three: keep the original live sign predicates but express only "
            "quotient and remainder negation as a prefix; bit zero passes, each later bit toggles when "
            "predicate and any lower bit is one. Do not edit reset, counter, busy, handshake, partial "
            "writes or dividend launch logic.",
        ),
        (
            "divider-phase",
            "Keep the shift register and both always blocks with the original priorities and partial "
            "writes. Change the counter to three wrapping low bits and retain busy: the terminal event "
            "is busy AND counter zero, used both for last iteration and result-valid logic. Set counter "
            "to one on launch. Store only the low eight bits of the original negative divisor, still "
            "unreset. Restore implicit high one before the add; a zero divisor gives no carry out "
            "because the low byte remains zero. For quotient and remainder negation, bit 0 passes "
            "through and bit i XORs the existing live negation predicate AND reduction-OR of the input "
            "bits below i. Keep the dividend launch absolute value unchanged.",
        ),
        (
            "divider-registers",
            "Reduce saved state using only the bits read after load, keep the recurrence arithmetic and "
            "all output observation cycles identical. Try a separate state/control change if arithmetic "
            "experiments were slow.",
        ),
    ),
    "general": (
        (
            "reduce-cone",
            "Identify the dominant arithmetic, mux or register cone. Remove redundant logic and "
            "reorganize the measured worst path.",
        ),
        (
            "new-datapath",
            "Choose an alternate datapath, arithmetic partition or state encoding. Carry through exact "
            "width, cycle and initialization semantics.",
        ),
        (
            "share-structure",
            "Share work or eliminate stored bits proven redundant. Preserve interface, observed data and "
            "throughput.",
        ),
    ),
}


def classify(src, profile):
    cells = profile["cells"]
    adds, subs = cells.get("$add", 0), cells.get("$sub", 0)
    if profile.get("valid_chains") and adds >= 2:
        return "pipelined-sum"
    if profile.get("register_bits"):
        if "memory" in profile["tags"] and re.search(r"\breg\s+\[\d+:\d+\]\s+\w+\s*\[", src):
            return "stack"
        if re.search(r"\{1'b0,\s*\w+\}\s*\+\s*\w+\s*;", src) and re.search(r"\?\s*~\w+\s*\+", src):
            return "iterative-arithmetic"
        if adds and re.search(r"==\s*'d\d+", src) and any(
            port["direction"] == "output" and port["width"] > 1 for port in profile["ports"].values()
        ):
            return "batch-accumulator"
        return "general"
    if len(CMP.findall(src)) >= 4:
        return "unrolled-compare-subtract"
    if adds and subs and re.search(r"\[\w+-1\].*?==.*?\[\w+-1\]", src):
        return "signed-magnitude"
    if adds and "$pmux" in cells and len(re.findall(r"\bcase\s*\(", src)) >= 2:
        return "round"
    if not adds and not subs and cells.get("$mux", 0) >= 4 and len(profile["modules"]) > 1:
        return "shift"
    return "general"
