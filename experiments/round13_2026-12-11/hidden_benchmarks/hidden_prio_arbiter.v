module hidden_prio_arbiter (
    input  wire [7:0] req_i,
    input  wire [7:0] mask_i,
    output reg  [7:0] gnt_o,
    output reg  [2:0] idx_o,
    output reg        any_o
);
    wire [7:0] eff = req_i & ~mask_i;

    always @(*) begin
        gnt_o = 8'b0;
        idx_o = 3'd0;
        any_o = 1'b0;
        if (eff[0]) begin
            gnt_o = 8'b0000_0001; idx_o = 3'd0; any_o = 1'b1;
        end else if (eff[1]) begin
            gnt_o = 8'b0000_0010; idx_o = 3'd1; any_o = 1'b1;
        end else if (eff[2]) begin
            gnt_o = 8'b0000_0100; idx_o = 3'd2; any_o = 1'b1;
        end else if (eff[3]) begin
            gnt_o = 8'b0000_1000; idx_o = 3'd3; any_o = 1'b1;
        end else if (eff[4]) begin
            gnt_o = 8'b0001_0000; idx_o = 3'd4; any_o = 1'b1;
        end else if (eff[5]) begin
            gnt_o = 8'b0010_0000; idx_o = 3'd5; any_o = 1'b1;
        end else if (eff[6]) begin
            gnt_o = 8'b0100_0000; idx_o = 3'd6; any_o = 1'b1;
        end else if (eff[7]) begin
            gnt_o = 8'b1000_0000; idx_o = 3'd7; any_o = 1'b1;
        end
    end
endmodule
