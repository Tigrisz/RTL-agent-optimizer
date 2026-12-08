module div_16bit (
    input  logic [15:0] A,
    input  logic [7:0] B,
    output logic [15:0] result,
    output logic [15:0] odd
);

    logic [15:0] a_reg;
    logic [7:0] b_reg;
    logic [7:0] nb;
    logic [7:0] negB;

    logic [7:0] initial_remainder;
    logic gt_init;
    logic [0:0] q8;
    logic [7:0] remainder0;

    logic [7:0] low7;
    logic [8:0] sum7;
    logic gt7;
    logic [7:0] diff7;
    logic [0:0] q7;
    logic [7:0] remainder7;

    logic [7:0] low6;
    logic [8:0] sum6;
    logic gt6;
    logic [7:0] diff6;
    logic [0:0] q6;
    logic [7:0] remainder6;

    logic [7:0] low5;
    logic [8:0] sum5;
    logic gt5;
    logic [7:0] diff5;
    logic [0:0] q5;
    logic [7:0] remainder5;

    logic [7:0] low4;
    logic [8:0] sum4;
    logic gt4;
    logic [7:0] diff4;
    logic [0:0] q4;
    logic [7:0] remainder4;

    logic [7:0] low3;
    logic [8:0] sum3;
    logic gt3;
    logic [7:0] diff3;
    logic [0:0] q3;
    logic [7:0] remainder3;

    logic [7:0] low2;
    logic [8:0] sum2;
    logic gt2;
    logic [7:0] diff2;
    logic [0:0] q2;
    logic [7:0] remainder2;

    logic [7:0] low1;
    logic [8:0] sum1;
    logic gt1;
    logic [7:0] diff1;
    logic [0:0] q1;
    logic [7:0] remainder1;

    logic [7:0] low0;
    logic [8:0] sum0;
    logic gt0;
    logic [7:0] diff0;
    logic [0:0] q0;
    logic [7:0] remainder_final;

    logic b_nonzero;
    logic [8:0] quotient9;

    assign result = b_nonzero ? 16'(unsigned'(quotient9)) : 16'd0;
    assign odd    = b_nonzero ? 16'(unsigned'(remainder_final)) : 16'd0;

    assign a_reg = A;
    assign b_reg = B;
    assign nb    = ~b_reg;
    assign negB  = nb + 8'd1;

    // Initial stage: compare 8-bit initial_remainder strictly > B
    assign initial_remainder = a_reg[15:8];
    assign gt_init = (initial_remainder > b_reg);
    assign q8 = gt_init ? 1'd1 : 1'd0;
    assign remainder0 = gt_init ? (initial_remainder - b_reg) : initial_remainder;

    // Stage 7: candidate = {remainder0, a_reg[7]}
    assign low7 = {remainder0[6:0], a_reg[7]};
    assign sum7 = {1'b0, low7} + {1'b0, nb};
    assign gt7 = remainder0[7] | sum7[8];
    assign diff7 = low7 + negB;
    assign q7 = gt7 ? 1'd1 : 1'd0;
    assign remainder7 = gt7 ? diff7 : low7;

    // Stage 6
    assign low6 = {remainder7[6:0], a_reg[6]};
    assign sum6 = {1'b0, low6} + {1'b0, nb};
    assign gt6 = remainder7[7] | sum6[8];
    assign diff6 = low6 + negB;
    assign q6 = gt6 ? 1'd1 : 1'd0;
    assign remainder6 = gt6 ? diff6 : low6;

    // Stage 5
    assign low5 = {remainder6[6:0], a_reg[5]};
    assign sum5 = {1'b0, low5} + {1'b0, nb};
    assign gt5 = remainder6[7] | sum5[8];
    assign diff5 = low5 + negB;
    assign q5 = gt5 ? 1'd1 : 1'd0;
    assign remainder5 = gt5 ? diff5 : low5;

    // Stage 4
    assign low4 = {remainder5[6:0], a_reg[4]};
    assign sum4 = {1'b0, low4} + {1'b0, nb};
    assign gt4 = remainder5[7] | sum4[8];
    assign diff4 = low4 + negB;
    assign q4 = gt4 ? 1'd1 : 1'd0;
    assign remainder4 = gt4 ? diff4 : low4;

    // Stage 3
    assign low3 = {remainder4[6:0], a_reg[3]};
    assign sum3 = {1'b0, low3} + {1'b0, nb};
    assign gt3 = remainder4[7] | sum3[8];
    assign diff3 = low3 + negB;
    assign q3 = gt3 ? 1'd1 : 1'd0;
    assign remainder3 = gt3 ? diff3 : low3;

    // Stage 2
    assign low2 = {remainder3[6:0], a_reg[2]};
    assign sum2 = {1'b0, low2} + {1'b0, nb};
    assign gt2 = remainder3[7] | sum2[8];
    assign diff2 = low2 + negB;
    assign q2 = gt2 ? 1'd1 : 1'd0;
    assign remainder2 = gt2 ? diff2 : low2;

    // Stage 1
    assign low1 = {remainder2[6:0], a_reg[1]};
    assign sum1 = {1'b0, low1} + {1'b0, nb};
    assign gt1 = remainder2[7] | sum1[8];
    assign diff1 = low1 + negB;
    assign q1 = gt1 ? 1'd1 : 1'd0;
    assign remainder1 = gt1 ? diff1 : low1;

    // Stage 0
    assign low0 = {remainder1[6:0], a_reg[0]};
    assign sum0 = {1'b0, low0} + {1'b0, nb};
    assign gt0 = remainder1[7] | sum0[8];
    assign diff0 = low0 + negB;
    assign q0 = gt0 ? 1'd1 : 1'd0;
    assign remainder_final = gt0 ? diff0 : low0;

    assign b_nonzero = (b_reg != 8'd0);
    assign quotient9 = {q8, q7, q6, q5, q4, q3, q2, q1, q0};

endmodule
