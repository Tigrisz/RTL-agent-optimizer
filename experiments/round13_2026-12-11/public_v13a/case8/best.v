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
    reg dividend_sign, divisor_sign;
    reg [15:0] SR;
    reg [8:0] NEG_DIVISOR;
    wire [7:0] REMAINER, QUOTIENT;
    assign REMAINER = SR[15:8];
    assign QUOTIENT = SR[7:0];

    wire [7:0] divident_abs;
    wire [7:0] remainer, quotient;
    wire neg_rem = sign & dividend_sign;
    wire neg_quo = sign & (dividend_sign ^ divisor_sign);

    assign divident_abs = (sign & dividend[7]) ? (~dividend + 8'd1) : dividend;
    assign remainer = neg_rem ? (~REMAINER + 8'd1) : REMAINER;
    assign quotient = neg_quo ? (~QUOTIENT + 8'd1) : QUOTIENT;
    assign result = {remainer, quotient};

    wire CO;
    wire [8:0] sub_result;
    wire [8:0] mux_result;

    wire [8:0] csa_a = {1'b0, REMAINER};
    wire [8:0] csa_b = NEG_DIVISOR;
    wire [3:0] lo_sum;
    wire lo_co;
    assign {lo_co, lo_sum} = {1'b0, csa_a[3:0]} + {1'b0, csa_b[3:0]};
    wire [5:0] hi0 = {1'b0, csa_a[8:4]} + {1'b0, csa_b[8:4]};
    wire [5:0] hi1 = {1'b0, csa_a[8:4]} + {1'b0, csa_b[8:4]} + 1'b1;
    assign {CO, sub_result} = {(lo_co ? hi1 : hi0), lo_sum};

    assign mux_result = CO ? sub_result : {1'b0, REMAINER};

    reg [3:0] cnt;
    reg start_cnt;
    always @(posedge clk) begin
        if (rst) begin
            SR <= 0;
            dividend_sign <= 0;
            divisor_sign <= 0;
            cnt <= 0;
            start_cnt <= 1'b0;
        end
        else if (~start_cnt & opn_valid & ~res_valid) begin
            cnt <= 1;
            start_cnt <= 1'b1;
            dividend_sign <= dividend[7];
            divisor_sign <= divisor[7];
            SR[15:0] <= {7'b0, divident_abs, 1'b0};
            NEG_DIVISOR <= (sign & divisor[7]) ? {1'b1, divisor} : (~{1'b0, divisor} + 9'd1);
        end
        else if (start_cnt) begin
            if (cnt[3]) begin
                cnt <= 0;
                start_cnt <= 1'b0;
                SR[15:8] <= mux_result[7:0];
                SR[0] <= CO;
            end
            else begin
                cnt <= cnt + 4'd1;
                SR[15:0] <= {mux_result[6:0], SR[7:1], CO, 1'b0};
            end
        end
    end

    wire data_go;
    assign data_go = res_valid & res_ready;
    always @(posedge clk) begin
        res_valid <= rst     ? 1'b0 :
                     cnt[3]  ? 1'b1 :
                     data_go ? 1'b0 : res_valid;
    end
endmodule
