module LIFObuffer (
    input [3:0] dataIn,
    input RW,
    input EN,
    input Rst,
    input clk,
    output reg EMPTY,
    output reg FULL,
    output reg [3:0] dataOut
);

    reg [3:0] stack_mem[0:3];
    reg [1:0] idx;
    reg empty_r;
    integer i;

    always @ (posedge clk) begin
        if (EN != 0) begin
            if (Rst == 1) begin
                idx = 2'd0;
                empty_r = 1'b1;
                EMPTY = 1'b1;
                dataOut = 4'h0;
                for (i = 0; i < 4; i = i + 1) begin
                    stack_mem[i] = 0;
                end
            end else begin
                FULL = (empty_r == 1'b0) && (idx == 2'd0);
                EMPTY = empty_r;
                dataOut = 4'hx;
                if (FULL == 1'b0 && RW == 1'b0) begin
                    idx = idx - 1'b1;
                    empty_r = 1'b0;
                    FULL = (idx == 2'd0);
                    EMPTY = 1'b0;
                    stack_mem[idx] = dataIn;
                end else if (EMPTY == 1'b0 && RW == 1'b1) begin
                    dataOut = stack_mem[idx];
                    idx = idx + 1'b1;
                    empty_r = (idx == 2'd0);
                    FULL = 1'b0;
                    EMPTY = empty_r;
                end
            end
        end
    end
endmodule
