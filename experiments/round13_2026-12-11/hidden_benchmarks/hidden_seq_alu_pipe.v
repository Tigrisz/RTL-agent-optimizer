module hidden_seq_alu_pipe #(
    parameter WIDTH = 32
) (
    input  wire               clk_i,
    input  wire               rst_ni,
    input  wire               valid_i,
    input  wire [1:0]         op_i,
    input  wire [WIDTH-1:0]   opa_i,
    input  wire [WIDTH-1:0]   opb_i,
    input  wire [7:0]         tag_i,
    output reg                valid_o,
    output reg  [WIDTH:0]     res_o,
    output reg                zero_o,
    output reg                tag_msb_o
);
    // Stage 1: split operands and delay upper half across pipeline registers
    reg        v_s1, v_s2;
    reg [1:0]  op_s1, op_s2;
    reg [7:0]  tag_s1, tag_s2;

    reg [15:0] a_hi_ff1, b_hi_ff1;
    reg [15:0] a_hi_ff2, b_hi_ff2;
    reg [15:0] sum_lo_s1, sum_lo_s2;
    reg        carry_lo_s1, carry_lo_s2;

    always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            v_s1        <= 1'b0;
            op_s1       <= 2'd0;
            tag_s1      <= 8'd0;
            a_hi_ff1    <= 16'd0;
            b_hi_ff1    <= 16'd0;
            sum_lo_s1   <= 16'd0;
            carry_lo_s1 <= 1'b0;
        end else begin
            v_s1     <= valid_i;
            op_s1    <= op_i;
            tag_s1   <= tag_i;
            a_hi_ff1 <= opa_i[31:16];
            b_hi_ff1 <= opb_i[31:16];
            if (valid_i) begin
                if (op_i[0]) begin
                    {carry_lo_s1, sum_lo_s1} <= {1'b0, opa_i[15:0]} + {1'b0, ~opb_i[15:0]} + 17'd1;
                end else begin
                    {carry_lo_s1, sum_lo_s1} <= {1'b0, opa_i[15:0]} + {1'b0, opb_i[15:0]};
                end
            end
        end
    end

    always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            v_s2        <= 1'b0;
            op_s2       <= 2'd0;
            tag_s2      <= 8'd0;
            a_hi_ff2    <= 16'd0;
            b_hi_ff2    <= 16'd0;
            sum_lo_s2   <= 16'd0;
            carry_lo_s2 <= 1'b0;
        end else begin
            v_s2        <= v_s1;
            op_s2       <= op_s1;
            tag_s2      <= tag_s1;
            a_hi_ff2    <= a_hi_ff1;
            b_hi_ff2    <= b_hi_ff1;
            sum_lo_s2   <= sum_lo_s1;
            carry_lo_s2 <= carry_lo_s1;
        end
    end

    wire [16:0] hi_add = {1'b0, a_hi_ff2} + {1'b0, b_hi_ff2} + {16'd0, carry_lo_s2};
    wire [16:0] hi_sub = {1'b0, a_hi_ff2} + {1'b0, ~b_hi_ff2} + {16'd0, carry_lo_s2};
    wire [16:0] hi_res = op_s2[0] ? hi_sub : hi_add;
    wire [WIDTH:0] full_res = {hi_res, sum_lo_s2};

    always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            valid_o   <= 1'b0;
            res_o     <= 33'd0;
            zero_o    <= 1'b0;
            tag_msb_o <= 1'b0;
        end else begin
            valid_o <= v_s2;
            if (v_s2) begin
                res_o     <= full_res;
                zero_o    <= (full_res == 33'd0);
                tag_msb_o <= tag_s2[7];
            end
        end
    end
endmodule
