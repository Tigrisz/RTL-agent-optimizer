module hidden_fir_mac (
    input  wire        clk_i,
    input  wire        rst_i,
    input  wire        en_i,
    input  wire [7:0]  x_i,
    output reg  [13:0] y_o,
    output reg         valid_o
);
    reg [7:0] d0, d1, d2, d3;
    wire [13:0] p0, p1, p2, p3;

    assign p0 = d0 * 6'd3;
    assign p1 = d1 * 6'd5;
    assign p2 = d2 * 6'd5;
    assign p3 = d3 * 6'd3;

    always @(posedge clk_i) begin
        if (rst_i) begin
            d0 <= 8'd0;
            d1 <= 8'd0;
            d2 <= 8'd0;
            d3 <= 8'd0;
            y_o <= 14'd0;
            valid_o <= 1'b0;
        end else if (en_i) begin
            d0 <= x_i;
            d1 <= d0;
            d2 <= d1;
            d3 <= d2;
            y_o <= p0 + p1 + p2 + p3;
            valid_o <= 1'b1;
        end else begin
            valid_o <= 1'b0;
        end
    end
endmodule
