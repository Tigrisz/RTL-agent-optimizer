`timescale 1ns/1ns
module verified_accu(
    input clk,
    input rst_n,
    input [7:0] data_in,
    input valid_in,
    output reg valid_out,
    output reg [9:0] data_out
);
    reg [1:0] count;
    wire add_cnt;
    wire end_cnt;
    wire [9:0] sum_next;
    wire first;

    assign add_cnt = !valid_out | valid_in;
    assign end_cnt = add_cnt && (count == 2'd3);
    assign first   = (count == 2'd0);
    assign sum_next = data_out + {2'b0, data_in};

    always @(posedge clk or negedge rst_n) begin
        if(!rst_n) count <= 2'd0;
        else if(add_cnt) count <= count + 2'd1;
    end

    always @(posedge clk or negedge rst_n) begin
        if(!rst_n) data_out <= 10'd0;
        else if(add_cnt)
            data_out <= first ? {2'b0, data_in} : sum_next;
    end

    always @(posedge clk or negedge rst_n) begin
        if(!rst_n) valid_out <= 1'b0;
        else valid_out <= end_cnt;
    end
endmodule
