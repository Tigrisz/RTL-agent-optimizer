`timescale 1ns/1ns

module verified_accu(
    input               clk         ,
    input               rst_n       ,
    input       [7:0]   data_in     ,
    input               valid_in    ,

    output  reg         valid_out   ,
    output  reg [9:0]   data_out
);

    reg [1:0] count;
    wire add_cnt;
    wire end_cnt;
    wire first;

    wire [9:0] din_ext = {2'b00, data_in};
    wire [9:0] sum_next = first ? din_ext : (data_out + din_ext);

    assign add_cnt = !valid_out | valid_in;
    assign end_cnt = add_cnt && (count == 2'd3);
    assign first   = (count == 2'd0);

    always @(posedge clk or negedge rst_n) begin
        if(!rst_n) begin
            count <= 2'd0;
        end
        else if(add_cnt) begin
            count <= count + 2'd1;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if(!rst_n) begin
            data_out <= 10'd0;
        end
        else if(add_cnt) begin
            data_out <= sum_next;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if(!rst_n) begin
            valid_out <= 1'b0;
        end
        else begin
            valid_out <= end_cnt;
        end
    end

endmodule
