`timescale 1ns/1ps
module verified_radix2_div(
    input wire clk,
    input wire rst,
    input wire [7:0] dividend,
    input wire [7:0] divisor,
    input wire sign,

    input wire opn_valid,
    output reg res_valid,
    input wire res_ready,
    output wire [15:0] result
);

    reg [15:0] SR;
    reg [7:0] NEG_LO;
    reg dividend_sign, divisor_sign;
    reg [2:0] cnt;
    reg done_r;

    wire [7:0] REMAINER = SR[15:8];
    wire [7:0] QUOTIENT = SR[7:0];

    wire neg_dividend = sign & dividend[7];
    wire [7:0] divident_abs = (dividend ^ {8{neg_dividend}}) + {7'b0, neg_dividend};

    wire neg_rem = sign & dividend_sign;
    wire [7:0] remainer = (REMAINER ^ {8{neg_rem}}) + {7'b0, neg_rem};

    wire neg_quot = sign & (dividend_sign ^ divisor_sign);
    wire [7:0] quotient = (QUOTIENT ^ {8{neg_quot}}) + {7'b0, neg_quot};

    assign result = {remainer, quotient};

    wire neg_divisor = sign & divisor[7];
    wire inv_cond = ~neg_divisor;
    wire [7:0] neg_lo_next = (divisor ^ {8{inv_cond}}) + {7'b0, inv_cond};

    wire [7:0] sum8;
    wire carry8;
    assign {carry8, sum8} = REMAINER + NEG_LO;
    wire neg_c = |NEG_LO;
    wire CO = neg_c & carry8;
    wire [7:0] mux8 = CO ? sum8 : REMAINER;

    wire idle = (cnt == 3'd0) && !done_r;
    wire busy = (cnt != 3'd0) && !done_r;
    wire done = done_r;

    always @(posedge clk) begin
        if (rst) begin
            SR <= 16'b0;
            NEG_LO <= 8'b0;
            dividend_sign <= 1'b0;
            divisor_sign <= 1'b0;
            cnt <= 3'd0;
            done_r <= 1'b0;
        end
        else if (done) begin
            cnt <= 3'd0;
            done_r <= 1'b0;
            SR[15:8] <= mux8;
            SR[0] <= CO;
        end
        else if (idle) begin
            if (opn_valid & ~res_valid) begin
                cnt <= 3'd1;
                done_r <= 1'b0;
                dividend_sign <= dividend[7];
                divisor_sign <= divisor[7];
                SR[15:0] <= {7'b0, divident_abs, 1'b0};
                NEG_LO <= neg_lo_next;
            end
        end
        else if (busy) begin
            cnt <= cnt + 3'd1;
            done_r <= (cnt == 3'd7);
            SR[15:0] <= {mux8[6:0], SR[7:1], CO, 1'b0};
        end
    end

    wire data_go = res_valid & res_ready;
    always @(posedge clk) begin
        if (rst)
            res_valid <= 1'b0;
        else if (done)
            res_valid <= 1'b1;
        else if (data_go)
            res_valid <= 1'b0;
    end
endmodule
