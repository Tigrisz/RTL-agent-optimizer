module verified_adder_64bit
#(
    parameter DATA_WIDTH = 64,
    parameter STG_WIDTH = 16
)
(
    input clk,
    input rst_n,
    input i_en,
    input [DATA_WIDTH-1:0] adda,
    input [DATA_WIDTH-1:0] addb,
    output [DATA_WIDTH:0] result,
    output reg o_en
);

// ---------------- Carry-Select Adder primitives ----------------
// 17-bit add with optional carry-in, split 8/9 with parallel hi segments.
// lo: bits [7:0], hi: bits [16:8] (9 bits)

function [16:0] cs_add17;
    input [16:0] x;
    input [16:0] y;
    input        cin;
    reg   [7:0]  lo;
    reg   [8:0]  hi0;
    reg   [8:0]  hi1;
    reg          lo_cout;
    reg   [8:0]  hi;
    begin
        {lo_cout, lo} = {1'b0, x[7:0]} + {1'b0, y[7:0]} + cin;
        hi0 = {1'b0, x[16:8]} + {1'b0, y[16:8]};
        hi1 = {1'b0, x[16:8]} + {1'b0, y[16:8]} + 9'd1;
        hi  = lo_cout ? hi1 : hi0;
        cs_add17 = {hi, lo};
    end
endfunction

reg stage1;
reg stage2;
reg stage3;

wire [STG_WIDTH-1:0] a1;
wire [STG_WIDTH-1:0] b1;
wire [STG_WIDTH-1:0] a2;
wire [STG_WIDTH-1:0] b2;
wire [STG_WIDTH-1:0] a3;
wire [STG_WIDTH-1:0] b3;
wire [STG_WIDTH-1:0] a4;
wire [STG_WIDTH-1:0] b4;

// Precomputed widened partial sums (W+1 bits) per stage
wire [STG_WIDTH:0] ps1;
wire [STG_WIDTH:0] ps2;
wire [STG_WIDTH:0] ps3;
wire [STG_WIDTH:0] ps4;

// Delayed widened partial sums replacing operand delay chains
reg [STG_WIDTH:0] ps2_ff1;
reg [STG_WIDTH:0] ps3_ff1;
reg [STG_WIDTH:0] ps3_ff2;
reg [STG_WIDTH:0] ps4_ff1;
reg [STG_WIDTH:0] ps4_ff2;
reg [STG_WIDTH:0] ps4_ff3;

reg c1;
reg c2;
reg c3;
reg c4;

reg [STG_WIDTH-1:0] s1;
reg [STG_WIDTH-1:0] s2;
reg [STG_WIDTH-1:0] s3;
reg [STG_WIDTH-1:0] s4;

reg [STG_WIDTH-1:0] s1_ff1;
reg [STG_WIDTH-1:0] s1_ff2;
reg [STG_WIDTH-1:0] s1_ff3;

reg [STG_WIDTH-1:0] s2_ff1;
reg [STG_WIDTH-1:0] s2_ff2;

reg [STG_WIDTH-1:0] s3_ff1;

assign a1 = adda[STG_WIDTH-1:0];
assign b1 = addb[STG_WIDTH-1:0];
assign a2 = adda[STG_WIDTH*2-1:STG_WIDTH];
assign b2 = addb[STG_WIDTH*2-1:STG_WIDTH];
assign a3 = adda[STG_WIDTH*3-1:STG_WIDTH*2];
assign b3 = addb[STG_WIDTH*3-1:STG_WIDTH*2];
assign a4 = adda[STG_WIDTH*4-1:STG_WIDTH*3];
assign b4 = addb[STG_WIDTH*4-1:STG_WIDTH*3];

// Precompute widened partial sums before delay chains (carry-select)
assign ps1 = cs_add17({1'b0, a1}, {1'b0, b1}, 1'b0);
assign ps2 = cs_add17({1'b0, a2}, {1'b0, b2}, 1'b0);
assign ps3 = cs_add17({1'b0, a3}, {1'b0, b3}, 1'b0);
assign ps4 = cs_add17({1'b0, a4}, {1'b0, b4}, 1'b0);

always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        stage1 <= 1'b0;
        stage2 <= 1'b0;
        stage3 <= 1'b0;
        o_en <= 1'b0;
    end
    else begin
        stage1 <= i_en;
        stage2 <= stage1;
        stage3 <= stage2;
        o_en <= stage3;
    end
end

always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        ps2_ff1 <= 'd0;
        ps3_ff1 <= 'd0;
        ps3_ff2 <= 'd0;
        ps4_ff1 <= 'd0;
        ps4_ff2 <= 'd0;
        ps4_ff3 <= 'd0;
    end
    else begin
        ps2_ff1 <= ps2;
        ps3_ff1 <= ps3;
        ps3_ff2 <= ps3_ff1;
        ps4_ff1 <= ps4;
        ps4_ff2 <= ps4_ff1;
        ps4_ff3 <= ps4_ff2;
    end
end

always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        s1_ff1 <= 'd0;
        s1_ff2 <= 'd0;
        s1_ff3 <= 'd0;
        s2_ff1 <= 'd0;
        s2_ff2 <= 'd0;
        s3_ff1 <= 'd0;
    end
    else begin
        s1_ff1 <= s1;
        s1_ff2 <= s1_ff1;
        s1_ff3 <= s1_ff2;
        s2_ff1 <= s2;
        s2_ff2 <= s2_ff1;
        s3_ff1 <= s3;
    end
end

always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        c1 <= 1'b0;
        s1 <= 'd0;
    end
    else if (i_en) begin
        {c1, s1} <= ps1;
    end
    else begin
        c1 <= c1;
        s1 <= s1;
    end
end

always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        c2 <= 1'b0;
        s2 <= 'd0;
    end
    else if (stage1) begin
        {c2, s2} <= cs_add17(ps2_ff1, {16'd0, c1}, 1'b0);
    end
    else begin
        c2 <= c2;
        s2 <= s2;
    end
end

always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        c3 <= 1'b0;
        s3 <= 'd0;
    end
    else if (stage2) begin
        {c3, s3} <= cs_add17(ps3_ff2, {16'd0, c2}, 1'b0);
    end
    else begin
        c3 <= c3;
        s3 <= s3;
    end
end

always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        c4 <= 1'b0;
        s4 <= 'd0;
    end
    else if (stage3) begin
        {c4, s4} <= cs_add17(ps4_ff3, {16'd0, c3}, 1'b0);
    end
    else begin
        c4 <= c4;
        s4 <= s4;
    end
end

assign result = {c4, s4, s3_ff1, s2_ff2, s1_ff3};

endmodule
