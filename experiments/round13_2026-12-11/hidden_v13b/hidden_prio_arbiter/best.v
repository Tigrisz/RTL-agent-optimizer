module hidden_prio_arbiter (
    input  wire [7:0] req_i,
    input  wire [7:0] mask_i,
    output reg  [7:0] gnt_o,
    output reg  [2:0] idx_o,
    output reg        any_o
);
    wire [7:0] eff = req_i & ~mask_i;

    // Parallel prefix: p[i] = 1 if no lower-or-equal request below i is set (i.e., i is lowest set bit)
    wire [7:0] p;
    assign p[0] = eff[0];
    assign p[1] = eff[1] & ~eff[0];
    assign p[2] = eff[2] & ~eff[1] & ~eff[0];
    assign p[3] = eff[3] & ~eff[2] & ~eff[1] & ~eff[0];
    assign p[4] = eff[4] & ~eff[3] & ~eff[2] & ~eff[1] & ~eff[0];
    assign p[5] = eff[5] & ~eff[4] & ~eff[3] & ~eff[2] & ~eff[1] & ~eff[0];
    assign p[6] = eff[6] & ~eff[5] & ~eff[4] & ~eff[3] & ~eff[2] & ~eff[1] & ~eff[0];
    assign p[7] = eff[7] & ~eff[6] & ~eff[5] & ~eff[4] & ~eff[3] & ~eff[2] & ~eff[1] & ~eff[0];

    always @(*) begin
        gnt_o = p;
        any_o = |eff;
        idx_o = {1'b0,1'b0,1'b0};
        if (p[7]) idx_o = 3'd7;
        else if (p[6]) idx_o = 3'd6;
        else if (p[5]) idx_o = 3'd5;
        else if (p[4]) idx_o = 3'd4;
        else if (p[3]) idx_o = 3'd3;
        else if (p[2]) idx_o = 3'd2;
        else if (p[1]) idx_o = 3'd1;
        else idx_o = 3'd0;
    end
endmodule
