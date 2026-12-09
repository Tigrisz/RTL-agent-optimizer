module div_16bit (
    input  logic [15:0] A,
    input  logic [7:0] B,
    output logic [15:0] result,
    output logic [15:0] odd
);

    logic [15:0] a_reg;
    logic [7:0] b_reg;
    logic [7:0] initial_remainder;
    logic initial_gt;
    logic [0:0] q8;
    logic [7:0] remainder0;
    logic [8:0] candidate7;
    logic gt7;
    logic [0:0] q7;
    logic [7:0] remainder7;
    logic [8:0] candidate6;
    logic gt6;
    logic [0:0] q6;
    logic [7:0] remainder6;
    logic [8:0] candidate5;
    logic gt5;
    logic [0:0] q5;
    logic [7:0] remainder5;
    logic [8:0] candidate4;
    logic gt4;
    logic [0:0] q4;
    logic [7:0] remainder4;
    logic [8:0] candidate3;
    logic gt3;
    logic [0:0] q3;
    logic [7:0] remainder3;
    logic [8:0] candidate2;
    logic gt2;
    logic [0:0] q2;
    logic [7:0] remainder2;
    logic [8:0] candidate1;
    logic gt1;
    logic [0:0] q1;
    logic [7:0] remainder1;
    logic [8:0] candidate0;
    logic gt0;
    logic [0:0] q0;
    logic [7:0] remainder_final;
    logic b_nonzero;
    logic [8:0] quotient9;

    logic [7:0] nb;
    logic [7:0] negB;
    logic [8:0] sum_nb7, sum_neg7;
    logic [8:0] sum_nb6, sum_neg6;
    logic [8:0] sum_nb5, sum_neg5;
    logic [8:0] sum_nb4, sum_neg4;
    logic [8:0] sum_nb3, sum_neg3;
    logic [8:0] sum_nb2, sum_neg2;
    logic [8:0] sum_nb1, sum_neg1;
    logic [8:0] sum_nb0, sum_neg0;

    assign result = ((b_nonzero) ? (16'($unsigned(quotient9))) : (16'd0));
    assign odd = ((b_nonzero) ? (16'($unsigned(remainder_final))) : (16'd0));
    assign a_reg = A;
    assign b_reg = B;
    assign initial_remainder = a_reg[15:8];
    assign initial_gt = ((initial_remainder) < (b_reg));
    assign q8 = ((((b_reg) < (initial_remainder))) ? (1'd1) : (1'd0));
    assign remainder0 = ((((b_reg) < (initial_remainder))) ? (((initial_remainder) - (b_reg))) : (initial_remainder));

    assign nb = ~b_reg;
    assign negB = nb + 8'd1;

    assign candidate7 = {remainder0, a_reg[7:7]};
    assign sum_nb7  = {1'b0, candidate7[7:0]} + {1'b0, nb};
    assign sum_neg7 = {1'b0, candidate7[7:0]} + {1'b0, negB};
    assign gt7 = candidate7[8] | sum_nb7[8];
    assign q7 = gt7 ? 1'd1 : 1'd0;
    assign remainder7 = gt7 ? sum_neg7[7:0] : candidate7[7:0];

    assign candidate6 = {remainder7, a_reg[6:6]};
    assign sum_nb6  = {1'b0, candidate6[7:0]} + {1'b0, nb};
    assign sum_neg6 = {1'b0, candidate6[7:0]} + {1'b0, negB};
    assign gt6 = candidate6[8] | sum_nb6[8];
    assign q6 = gt6 ? 1'd1 : 1'd0;
    assign remainder6 = gt6 ? sum_neg6[7:0] : candidate6[7:0];

    assign candidate5 = {remainder6, a_reg[5:5]};
    assign sum_nb5  = {1'b0, candidate5[7:0]} + {1'b0, nb};
    assign sum_neg5 = {1'b0, candidate5[7:0]} + {1'b0, negB};
    assign gt5 = candidate5[8] | sum_nb5[8];
    assign q5 = gt5 ? 1'd1 : 1'd0;
    assign remainder5 = gt5 ? sum_neg5[7:0] : candidate5[7:0];

    assign candidate4 = {remainder5, a_reg[4:4]};
    assign sum_nb4  = {1'b0, candidate4[7:0]} + {1'b0, nb};
    assign sum_neg4 = {1'b0, candidate4[7:0]} + {1'b0, negB};
    assign gt4 = candidate4[8] | sum_nb4[8];
    assign q4 = gt4 ? 1'd1 : 1'd0;
    assign remainder4 = gt4 ? sum_neg4[7:0] : candidate4[7:0];

    assign candidate3 = {remainder4, a_reg[3:3]};
    assign sum_nb3  = {1'b0, candidate3[7:0]} + {1'b0, nb};
    assign sum_neg3 = {1'b0, candidate3[7:0]} + {1'b0, negB};
    assign gt3 = candidate3[8] | sum_nb3[8];
    assign q3 = gt3 ? 1'd1 : 1'd0;
    assign remainder3 = gt3 ? sum_neg3[7:0] : candidate3[7:0];

    assign candidate2 = {remainder3, a_reg[2:2]};
    assign sum_nb2  = {1'b0, candidate2[7:0]} + {1'b0, nb};
    assign sum_neg2 = {1'b0, candidate2[7:0]} + {1'b0, negB};
    assign gt2 = candidate2[8] | sum_nb2[8];
    assign q2 = gt2 ? 1'd1 : 1'd0;
    assign remainder2 = gt2 ? sum_neg2[7:0] : candidate2[7:0];

    assign candidate1 = {remainder2, a_reg[1:1]};
    assign sum_nb1  = {1'b0, candidate1[7:0]} + {1'b0, nb};
    assign sum_neg1 = {1'b0, candidate1[7:0]} + {1'b0, negB};
    assign gt1 = candidate1[8] | sum_nb1[8];
    assign q1 = gt1 ? 1'd1 : 1'd0;
    assign remainder1 = gt1 ? sum_neg1[7:0] : candidate1[7:0];

    assign candidate0 = {remainder1, a_reg[0:0]};
    assign sum_nb0  = {1'b0, candidate0[7:0]} + {1'b0, nb};
    assign sum_neg0 = {1'b0, candidate0[7:0]} + {1'b0, negB};
    assign gt0 = candidate0[8] | sum_nb0[8];
    assign q0 = gt0 ? 1'd1 : 1'd0;
    assign remainder_final = gt0 ? sum_neg0[7:0] : candidate0[7:0];

    assign b_nonzero = ((b_reg) != (8'd0));
    assign quotient9 = {q8, q7, q6, q5, q4, q3, q2, q1, q0};

endmodule
