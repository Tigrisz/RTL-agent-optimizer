module fixed_point_subtractor #(
	parameter Q = 15,
	parameter N = 32
	)
	(
    input [N-1:0] a,
    input [N-1:0] b,
    output [N-1:0] c
    );

wire sa = a[N-1];
wire sb = b[N-1];
wire [N-2:0] ma = a[N-2:0];
wire [N-2:0] mb = b[N-2:0];
wire same = (sa == sb);
wire a_gt_b = (ma > mb);

wire [N-2:0] mag_sub = ma - mb;
wire [N-2:0] mag_add = ma + mb;

wire [N-2:0] zsa = (ma ^ mb) ^ {(ma[N-3:0] | mb[N-3:0]), 1'b0};
wire add_is_zero = ~(|zsa);

wire [N-2:0] mag = same ? mag_sub : mag_add;

wire sign_mixed = (sa == 1'b0) ? (a_gt_b ? 1'b0 : (add_is_zero ? 1'b0 : 1'b1))
                               : (a_gt_b ? (add_is_zero ? 1'b0 : 1'b1) : 1'b0);
wire sign = same ? sa : sign_mixed;

assign c = {sign, mag};

endmodule
