module fixed_point_subtractor #(
	parameter Q = 15,
	parameter N = 32
	)
	(
    input [N-1:0] a,
    input [N-1:0] b,
    output [N-1:0] c
    );

wire [N-2:0] a_mag = a[N-2:0];
wire [N-2:0] b_mag = b[N-2:0];

// Shared magnitude sum (used by both mixed-sign branches)
wire [N-2:0] mag_sum = a_mag + b_mag;

// Strict greater-than on magnitudes
wire mag_gt = (a_mag > b_mag);

// Zero-Sum Anticipation: detect mag_sum == 0 without carry propagation
wire [N-2:0] zsa = (a_mag ^ b_mag) ^ { (a_mag[N-3:0] | b_mag[N-3:0]), 1'b0 };
wire sum_zero = ~(|zsa);

// Shared magnitude difference (used by same-sign branch)
wire [N-2:0] mag_diff = a_mag - b_mag;

// Sign logic for mixed-sign branches, factored out of the branch bodies
// a>=0, b<0 : sign = mag_gt ? 0 : (sum_zero ? 0 : 1)
// a<0, b>=0 : sign = mag_gt ? (sum_zero ? 0 : 1) : 0
wire mixed_sign_a_pos = (a[N-1] == 1'b0);
wire mag_gt_or_nz = mag_gt | ~sum_zero; // mag_gt OR (sum != 0)
wire mixed_sign = (mag_gt_or_nz) & ~sum_zero; // true when result should be negative

// Unified sign for mixed-sign case:
//   a>=0,b<0: negative iff !mag_gt && !sum_zero
//   a<0,b>=0: negative iff  mag_gt && !sum_zero
wire neg_when_a_pos = ~mag_gt & ~sum_zero;
wire neg_when_a_neg =  mag_gt & ~sum_zero;
wire mixed_sign_bit = mixed_sign_a_pos ? neg_when_a_pos : neg_when_a_neg;

// Final selection muxes (moved ahead of arithmetic result selection)
wire same_sign = (a[N-1] == b[N-1]);

wire [N-2:0] res_mag = same_sign ? mag_diff : mag_sum;
wire         res_sign = same_sign ? a[N-1] : mixed_sign_bit;

assign c = { res_sign, res_mag };

endmodule
