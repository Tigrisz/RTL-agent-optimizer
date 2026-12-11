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

wire [STG_WIDTH:0] p1;
wire [STG_WIDTH:0] p2;
wire [STG_WIDTH:0] p3;
wire [STG_WIDTH:0] p4;

reg [STG_WIDTH:0] p2_ff1;

reg [STG_WIDTH:0] p3_ff1;
reg [STG_WIDTH:0] p3_ff2;

reg [STG_WIDTH:0] p4_ff1;
reg [STG_WIDTH:0] p4_ff2;
reg [STG_WIDTH:0] p4_ff3;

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

localparam HALF = STG_WIDTH/2;

wire [HALF-1:0] a1_lo = a1[HALF-1:0];
wire [HALF-1:0] b1_lo = b1[HALF-1:0];
wire [HALF-1:0] a1_hi = a1[STG_WIDTH-1:HALF];
wire [HALF-1:0] b1_hi = b1[STG_WIDTH-1:HALF];
wire [HALF:0] p1_lo = {1'b0,a1_lo} + {1'b0,b1_lo};
wire [HALF:0] p1_hi0 = {1'b0,a1_hi} + {1'b0,b1_hi};
wire [HALF:0] p1_hi1 = {1'b0,a1_hi} + {1'b0,b1_hi} + 1'b1;
wire [HALF:0] p1_hi = p1_lo[HALF] ? p1_hi1 : p1_hi0;
assign p1 = {p1_hi[HALF], p1_hi[HALF-1:0], p1_lo[HALF-1:0]};

wire [HALF-1:0] a2_lo = a2[HALF-1:0];
wire [HALF-1:0] b2_lo = b2[HALF-1:0];
wire [HALF-1:0] a2_hi = a2[STG_WIDTH-1:HALF];
wire [HALF-1:0] b2_hi = b2[STG_WIDTH-1:HALF];
wire [HALF:0] p2_lo = {1'b0,a2_lo} + {1'b0,b2_lo};
wire [HALF:0] p2_hi0 = {1'b0,a2_hi} + {1'b0,b2_hi};
wire [HALF:0] p2_hi1 = {1'b0,a2_hi} + {1'b0,b2_hi} + 1'b1;
wire [HALF:0] p2_hi = p2_lo[HALF] ? p2_hi1 : p2_hi0;
assign p2 = {p2_hi[HALF], p2_hi[HALF-1:0], p2_lo[HALF-1:0]};

wire [HALF-1:0] a3_lo = a3[HALF-1:0];
wire [HALF-1:0] b3_lo = b3[HALF-1:0];
wire [HALF-1:0] a3_hi = a3[STG_WIDTH-1:HALF];
wire [HALF-1:0] b3_hi = b3[STG_WIDTH-1:HALF];
wire [HALF:0] p3_lo = {1'b0,a3_lo} + {1'b0,b3_lo};
wire [HALF:0] p3_hi0 = {1'b0,a3_hi} + {1'b0,b3_hi};
wire [HALF:0] p3_hi1 = {1'b0,a3_hi} + {1'b0,b3_hi} + 1'b1;
wire [HALF:0] p3_hi = p3_lo[HALF] ? p3_hi1 : p3_hi0;
assign p3 = {p3_hi[HALF], p3_hi[HALF-1:0], p3_lo[HALF-1:0]};

wire [HALF-1:0] a4_lo = a4[HALF-1:0];
wire [HALF-1:0] b4_lo = b4[HALF-1:0];
wire [HALF-1:0] a4_hi = a4[STG_WIDTH-1:HALF];
wire [HALF-1:0] b4_hi = b4[STG_WIDTH-1:HALF];
wire [HALF:0] p4_lo = {1'b0,a4_lo} + {1'b0,b4_lo};
wire [HALF:0] p4_hi0 = {1'b0,a4_hi} + {1'b0,b4_hi};
wire [HALF:0] p4_hi1 = {1'b0,a4_hi} + {1'b0,b4_hi} + 1'b1;
wire [HALF:0] p4_hi = p4_lo[HALF] ? p4_hi1 : p4_hi0;
assign p4 = {p4_hi[HALF], p4_hi[HALF-1:0], p4_lo[HALF-1:0]};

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
        p2_ff1 <= 'd0;
        p3_ff1 <= 'd0;
        p3_ff2 <= 'd0;
        p4_ff1 <= 'd0;
        p4_ff2 <= 'd0;
        p4_ff3 <= 'd0;
    end
    else begin
        p2_ff1 <= p2;
        p3_ff1 <= p3;
        p3_ff2 <= p3_ff1;
        p4_ff1 <= p4;
        p4_ff2 <= p4_ff1;
        p4_ff3 <= p4_ff2;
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
        {c1, s1} <= p1;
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
        {c2, s2} <= p2_ff1 + c1;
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
        {c3, s3} <= p3_ff2 + c2;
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
        {c4, s4} <= p4_ff3 + c3;
    end
    else begin
        c4 <= c4;
        s4 <= s4;
    end
end

assign result = {c4, s4, s3_ff1, s2_ff2, s1_ff3};

endmodule
