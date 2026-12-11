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
    logic initial_gt;
    logic [0:0] q8;
    logic [7:0] remainder0;

    logic [8:0] candidate7, candidate6, candidate5, candidate4, candidate3, candidate2, candidate1, candidate0;
    logic [8:0] sum_nb7, sum_nb6, sum_nb5, sum_nb4, sum_nb3, sum_nb2, sum_nb1, sum_nb0;
    logic gt7, gt6, gt5, gt4, gt3, gt2, gt1, gt0;
    logic [0:0] q7, q6, q5, q4, q3, q2, q1, q0;
    logic [7:0] remainder7, remainder6, remainder5, remainder4, remainder3, remainder2, remainder1, remainder_final;
    logic b_nonzero;
    logic [8:0] quotient9;

    assign result = b_nonzero ? 16'(unsigned'(quotient9)) : 16'd0;
    assign odd = b_nonzero ? 16'(unsigned'(remainder_final)) : 16'd0;
    assign a_reg = A;
    assign b_reg = B;

    assign nb = ~b_reg;
    assign negB = nb + 8'd1;

    assign initial_remainder = a_reg[15:8];
    assign initial_gt = initial_remainder < b_reg;
    assign q8 = b_reg < initial_remainder ? 1'd1 : 1'd0;
    assign remainder0 = b_reg < initial_remainder ? (initial_remainder - b_reg) : initial_remainder;

    assign candidate7 = {remainder0, a_reg[7]};
    assign sum_nb7 = {1'b0, candidate7[7:0]} + {1'b0, nb};
    assign gt7 = candidate7[8] | sum_nb7[8];
    assign q7 = gt7 ? 1'd1 : 1'd0;
    assign remainder7 = gt7 ? (candidate7[7:0] + negB) : candidate7[7:0];

    assign candidate6 = {remainder7, a_reg[6]};
    assign sum_nb6 = {1'b0, candidate6[7:0]} + {1'b0, nb};
    assign gt6 = candidate6[8] | sum_nb6[8];
    assign q6 = gt6 ? 1'd1 : 1'd0;
    assign remainder6 = gt6 ? (candidate6[7:0] + negB) : candidate6[7:0];

    assign candidate5 = {remainder6, a_reg[5]};
    assign sum_nb5 = {1'b0, candidate5[7:0]} + {1'b0, nb};
    assign gt5 = candidate5[8] | sum_nb5[8];
    assign q5 = gt5 ? 1'd1 : 1'd0;
    assign remainder5 = gt5 ? (candidate5[7:0] + negB) : candidate5[7:0];

    assign candidate4 = {remainder5, a_reg[4]};
    assign sum_nb4 = {1'b0, candidate4[7:0]} + {1'b0, nb};
    assign gt4 = candidate4[8] | sum_nb4[8];
    assign q4 = gt4 ? 1'd1 : 1'd0;
    assign remainder4 = gt4 ? (candidate4[7:0] + negB) : candidate4[7:0];

    assign candidate3 = {remainder4, a_reg[3]};
    assign sum_nb3 = {1'b0, candidate3[7:0]} + {1'b0, nb};
    assign gt3 = candidate3[8] | sum_nb3[8];
    assign q3 = gt3 ? 1'd1 : 1'd0;
    assign remainder3 = gt3 ? (candidate3[7:0] + negB) : candidate3[7:0];

    assign candidate2 = {remainder3, a_reg[2]};
    assign sum_nb2 = {1'b0, candidate2[7:0]} + {1'b0, nb};
    assign gt2 = candidate2[8] | sum_nb2[8];
    assign q2 = gt2 ? 1'd1 : 1'd0;
    assign remainder2 = gt2 ? (candidate2[7:0] + negB) : candidate2[7:0];

    assign candidate1 = {remainder2, a_reg[1]};
    assign sum_nb1 = {1'b0, candidate1[7:0]} + {1'b0, nb};
    assign gt1 = candidate1[8] | sum_nb1[8];
    assign q1 = gt1 ? 1'd1 : 1'd0;
    assign remainder1 = gt1 ? (candidate1[7:0] + negB) : candidate1[7:0];

    assign candidate0 = {remainder1, a_reg[0]};
    assign sum_nb0 = {1'b0, candidate0[7:0]} + {1'b0, nb};
    assign gt0 = candidate0[8] | sum_nb0[8];
    assign q0 = gt0 ? 1'd1 : 1'd0;
    assign remainder_final = gt0 ? (candidate0[7:0] + negB) : candidate0[7:0];

    assign b_nonzero = b_reg != 8'd0;
    assign quotient9 = {q8, q7, q6, q5, q4, q3, q2, q1, q0};

endmodule
