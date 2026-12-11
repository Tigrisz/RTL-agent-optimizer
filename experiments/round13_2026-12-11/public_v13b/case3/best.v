module fixed_point_subtractor #(
	parameter Q = 15,
	parameter N = 32
	)
	(
    input [N-1:0] a,
    input [N-1:0] b,
    output [N-1:0] c
    );

wire [N-2:0] ma = a[N-2:0];
wire [N-2:0] mb = b[N-2:0];
wire sa = a[N-1];
wire sb = b[N-1];

wire [N-2:0] diff = ma - mb;
wire [N-2:0] sum  = ma + mb;

wire [N-2:0] zsa = (ma ^ mb) ^ {(ma[N-2:0] | mb[N-2:0]), 1'b0};
wire sum_is_zero = ~(|zsa);

wire gt = (ma > mb);
wire same_sign = (sa == sb);
wire a_pos_b_neg = (~sa) & sb;

wire sign_mismatch = (a_pos_b_neg & ~gt) | (~a_pos_b_neg & gt);

wire [N-1:0] res_same = {sa, diff};
wire [N-1:0] res_mis  = {sign_mismatch & ~sum_is_zero, sum};

assign c = same_sign ? res_same : res_mis;

endmodule
