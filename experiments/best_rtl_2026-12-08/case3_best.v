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

wire same_sign = (sa == sb);
wire a_gt_b = (ma > mb);

wire [N-2:0] mag_sum = ma + mb;
wire [N-2:0] mag_diff = ma - mb;
wire mag_sum_zero = (mag_sum == {N-1{1'b0}});

// Opposite-sign sign selection:
//  a>=0,b<0 (sa=0,sb=1): sign = 0 if a_gt_b else (mag_sum_zero ? 0 : 1)
//  a<0,b>=0 (sa=1,sb=0): sign = (a_gt_b && !mag_sum_zero) ? 1 : 0
wire opp_sign_sel = (sa == 1'b0 && sb == 1'b1);
wire opp_sign_bit = opp_sign_sel
    ? (a_gt_b ? 1'b0 : (mag_sum_zero ? 1'b0 : 1'b1))
    : ((a_gt_b && !mag_sum_zero) ? 1'b1 : 1'b0);

wire [N-2:0] mag_out = same_sign ? mag_diff : mag_sum;
wire sign_out = same_sign ? sa : opp_sign_bit;

assign c = {sign_out, mag_out};

endmodule
