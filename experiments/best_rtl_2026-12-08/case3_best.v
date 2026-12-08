module fixed_point_subtractor #(
	parameter Q = 15,
	parameter N = 32
	)
	(
    input [N-1:0] a,
    input [N-1:0] b,
    output [N-1:0] c
    );

localparam W = N-1;

wire sa = a[N-1];
wire sb = b[N-1];
wire [W-1:0] ma = a[N-2:0];
wire [W-1:0] mb = b[N-2:0];

// Shared magnitude sum (used by all sign-differing branches)
wire [W-1:0] mag_sum = ma + mb;
// Shared magnitude difference (used by same-sign branch)
wire [W-1:0] mag_diff = ma - mb;

// Strict magnitude comparison ma > mb
wire gt = (ma > mb);

// Zero-sum anticipation for mag_sum == 0 (no carry propagation)
wire [W-1:0] zsa = (ma ^ mb) ^ {(ma[W-2:0] | mb[W-2:0]), 1'b0};
wire sum_is_zero = ~(|zsa);

wire same_sign = (sa == sb);

// Result magnitude and sign selection
wire [W-1:0] res_mag = same_sign ? mag_diff : mag_sum;

// Sign logic:
//  same_sign: res sign = sa
//  a>=0, b<0 (sa=0,sb=1): if ma>mb -> 0 else (sum==0 ? 0 : 1)
//  a<0, b>=0 (sa=1,sb=0): if ma>mb -> (sum==0 ? 0 : 1) else 0
wire diff_sign_case = (sa == 1'b0) ? (gt ? 1'b0 : (sum_is_zero ? 1'b0 : 1'b1))
                                    : (gt ? (sum_is_zero ? 1'b0 : 1'b1) : 1'b0);

wire res_sign = same_sign ? sa : diff_sign_case;

assign c = {res_sign, res_mag};

endmodule
