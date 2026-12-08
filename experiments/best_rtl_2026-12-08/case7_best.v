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

// Delayed partial sums (widened) replace delayed operand pairs.
reg [STG_WIDTH:0] ps2_ff1; // {carry,sum} of segment2 computed with cin=0, delayed 1 cycle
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
assign a2 = adda[STG_WIDTH*2-1:16];
assign b2 = addb[STG_WIDTH*2-1:16];
assign a3 = adda[STG_WIDTH*3-1:32];
assign b3 = addb[STG_WIDTH*3-1:32];
assign a4 = adda[STG_WIDTH*4-1:48];
assign b4 = addb[STG_WIDTH*4-1:48];

// Compact 2-segment (8+8) carry-select adder for STG_WIDTH=16.
function [STG_WIDTH:0] cs_add16;
    input [STG_WIDTH-1:0] x;
    input [STG_WIDTH-1:0] y;
    input cin;
    reg [7:0] lo_s;
    reg lo_c;
    reg [7:0] hi0_s;
    reg [7:0] hi1_s;
    reg [7:0] hi_s;
    reg hi_c0;
    reg hi_c1;
    reg hi_c;
    begin
        {lo_c, lo_s} = x[7:0] + y[7:0] + cin;
        {hi_c0, hi0_s} = x[15:8] + y[15:8];
        {hi_c1, hi1_s} = x[15:8] + y[15:8] + 1'b1;
        if (lo_c) begin
            hi_s = hi1_s;
            hi_c = hi_c1;
        end
        else begin
            hi_s = hi0_s;
            hi_c = hi_c0;
        end
        cs_add16 = {hi_c, hi_s, lo_s};
    end
endfunction

// Precompute widened partial sums of each segment (cin=0) before the delay chain.
wire [STG_WIDTH:0] sum1 = cs_add16(a1, b1, 1'b0);
wire [STG_WIDTH:0] ps2  = cs_add16(a2, b2, 1'b0);
wire [STG_WIDTH:0] ps3  = cs_add16(a3, b3, 1'b0);
wire [STG_WIDTH:0] ps4  = cs_add16(a4, b4, 1'b0);

// Add the delayed carry-in to the delayed partial sum (incrementer).
wire [STG_WIDTH:0] sum2 = ps2_ff1 + { {(STG_WIDTH){1'b0}}, c1 };
wire [STG_WIDTH:0] sum3 = ps3_ff2 + { {(STG_WIDTH){1'b0}}, c2 };
wire [STG_WIDTH:0] sum4 = ps4_ff3 + { {(STG_WIDTH){1'b0}}, c3 };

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

// Delay chain now carries widened partial sums instead of operand pairs.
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
        {c1, s1} <= sum1;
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
        {c2, s2} <= sum2;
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
        {c3, s3} <= sum3;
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
        {c4, s4} <= sum4;
    end
    else begin
        c4 <= c4;
        s4 <= s4;
    end
end

assign result = {c4, s4, s3_ff1, s2_ff2, s1_ff3};

endmodule
