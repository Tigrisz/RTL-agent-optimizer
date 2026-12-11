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
    reg [2:0] SP;
    integer i;

    wire do_push = (SP != 3'd0) && (RW == 1'b0);
    wire do_pop  = (SP[2] == 1'b0) && (RW == 1'b1);

    always @ (posedge clk) begin
        if (EN) begin
            if (Rst) begin
                SP = 3'd4;
                EMPTY = SP[2];
                dataOut = 4'h0;
                for (i = 0; i < 4; i = i + 1) begin
                    stack_mem[i] = 0;
                end
            end else begin
                FULL = ~(|SP);
                EMPTY = SP[2];
                dataOut = 4'hx;

                if (do_push) begin
                    SP = SP - 1'b1;
                    FULL = (SP == 3'd0);
                    EMPTY = SP[2];
                    stack_mem[SP] = dataIn;
                end else if (do_pop) begin
                    dataOut = stack_mem[SP];
                    SP = SP + 1;
                    FULL = (SP == 3'd0);
                    EMPTY = SP[2];
                end
            end
        end
    end
endmodule
