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

assign a1 = adda[STG_WIDTH-1:0];
assign b1 = addb[STG_WIDTH-1:0];
assign a2 = adda[STG_WIDTH*2-1:STG_WIDTH];
assign b2 = addb[STG_WIDTH*2-1:STG_WIDTH];
assign a3 = adda[STG_WIDTH*3-1:STG_WIDTH*2];
assign b3 = addb[STG_WIDTH*3-1:STG_WIDTH*2];
assign a4 = adda[STG_WIDTH*4-1:STG_WIDTH*3];
assign b4 = addb[STG_WIDTH*4-1:STG_WIDTH*3];

// ---- 2-segment (8+8) carry-select adder for W=16, result {cout, sum} ----
function [STG_WIDTH:0] cs_add16;
    input [STG_WIDTH-1:0] x;
    input [STG_WIDTH-1:0] y;
    reg [8:0] lo;
    reg [8:0] hi0;
    reg [8:0] hi1;
    begin
        lo  = {1'b0, x[7:0]}  + {1'b0, y[7:0]};
        hi0 = {1'b0, x[15:8]} + {1'b0, y[15:8]};
        hi1 = {1'b0, x[15:8]} + {1'b0, y[15:8]} + 9'd1;
        cs_add16 = { (lo[8] ? hi1[8] : hi0[8]),
                     (lo[8] ? hi1[7:0] : hi0[7:0]),
                     lo[7:0] };
    end
endfunction

// ---- 2-segment (9+8) carry-select adder for W+1=17, result {cout, sum} ----
function [STG_WIDTH+1:0] cs_add17;
    input [STG_WIDTH:0] x;
    input [STG_WIDTH:0] y;
    reg [9:0]  lo;
    reg [8:0]  hi0;
    reg [8:0]  hi1;
    begin
        lo  = {1'b0, x[8:0]}  + {1'b0, y[8:0]};
        hi0 = {1'b0, x[16:9]} + {1'b0, y[16:9]};
        hi1 = {1'b0, x[16:9]} + {1'b0, y[16:9]} + 9'd1;
        cs_add17 = { (lo[9] ? hi1[8] : hi0[8]),
                     (lo[9] ? hi1[7:0] : hi0[7:0]),
                     lo[8:0] };
    end
endfunction

// Widened partial sums precomputed one stage early (carry-select)
wire [STG_WIDTH:0] sum2_pre = cs_add16(a2, b2);
wire [STG_WIDTH:0] sum3_pre = cs_add16(a3, b3);
wire [STG_WIDTH:0] sum4_pre = cs_add16(a4, b4);

// Registered widened partial sums (replace a/b register pairs)
reg [STG_WIDTH:0] p2_ff1;
reg [STG_WIDTH:0] p3_ff1;
reg [STG_WIDTH:0] p3_ff2;
reg [STG_WIDTH:0] p4_ff1;
reg [STG_WIDTH:0] p4_ff2;
reg [STG_WIDTH:0] p4_ff3;

// Carry and sum registers per stage
reg c1, c2, c3, c4;
reg [STG_WIDTH-1:0] s1, s2, s3, s4;

// Delay chains for result slices
reg [STG_WIDTH-1:0] s1_ff1, s1_ff2, s1_ff3;
reg [STG_WIDTH-1:0] s2_ff1, s2_ff2;
reg [STG_WIDTH-1:0] s3_ff1;

// Stage adders using precomputed widened sums (carry-select increment)
wire [STG_WIDTH:0] stg2_sum = cs_add17(p2_ff1, {{STG_WIDTH{1'b0}}, c1});
wire [STG_WIDTH:0] stg3_sum = cs_add17(p3_ff2, {{STG_WIDTH{1'b0}}, c2});
wire [STG_WIDTH:0] stg4_sum = cs_add17(p4_ff3, {{STG_WIDTH{1'b0}}, c3});

// Stage 1 sum via carry-select
wire [STG_WIDTH:0] stg1_sum = cs_add16(a1, b1);

// Enable shift chain
always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        stage1 <= 1'b0;
        stage2 <= 1'b0;
        stage3 <= 1'b0;
        o_en   <= 1'b0;
    end
    else begin
        stage1 <= i_en;
        stage2 <= stage1;
        stage3 <= stage2;
        o_en   <= stage3;
    end
end

// Precompute registers (no enable gating; matches original a/b delay regs)
always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        p2_ff1 <= 'd0;
        p3_ff1 <= 'd0;
        p3_ff2 <= 'd0;
        p4_ff1 <= 'd0;
        p4_ff2 <= 'd0;
        p4_ff3 <= 'd0;
    end
    else begin
        p2_ff1 <= sum2_pre;
        p3_ff1 <= sum3_pre;
        p3_ff2 <= p3_ff1;
        p4_ff1 <= sum4_pre;
        p4_ff2 <= p4_ff1;
        p4_ff3 <= p4_ff2;
    end
end

// Result-slice delay chains (no enable gating; matches original)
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

// Stage 1: enabled by i_en
always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        c1 <= 1'b0;
        s1 <= 'd0;
    end
    else if (i_en) begin
        {c1, s1} <= stg1_sum;
    end
end

// Stage 2: enabled by stage1
always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        c2 <= 1'b0;
        s2 <= 'd0;
    end
    else if (stage1) begin
        {c2, s2} <= stg2_sum;
    end
end

// Stage 3: enabled by stage2
always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        c3 <= 1'b0;
        s3 <= 'd0;
    end
    else if (stage2) begin
        {c3, s3} <= stg3_sum;
    end
end

// Stage 4: enabled by stage3
always @(posedge clk, negedge rst_n) begin
    if (!rst_n) begin
        c4 <= 1'b0;
        s4 <= 'd0;
    end
    else if (stage3) begin
        {c4, s4} <= stg4_sum;
    end
end

assign result = {c4, s4, s3_ff1, s2_ff2, s1_ff3};

endmodule
