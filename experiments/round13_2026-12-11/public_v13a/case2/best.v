module fp_rounding #(
    parameter DAT_WIDTH = 24
) (
    input wire [DAT_WIDTH-1:0]  abs_value_i,
    input wire                  sign_i,
    input wire [1:0]            round_sticky_bits_i,
    input wire [2:0]            rnd_mode_i,
    input wire                  effective_subtraction_i,
    output wire [DAT_WIDTH-1:0] abs_rounded_o,
    output wire                 sign_o,
    output wire                 exact_zero_o
);

    localparam FRM_RNE = 3'b000;
    localparam FRM_RTZ = 3'b001;
    localparam FRM_RDN = 3'b010;
    localparam FRM_RUP = 3'b011;
    localparam FRM_RMM = 3'b100;

    wire sticky_or = |round_sticky_bits_i;
    wire rsb_msb = round_sticky_bits_i[1];
    wire rsb_lsb = round_sticky_bits_i[0];

    wire is_rne = (rnd_mode_i == FRM_RNE);
    wire is_rtz = (rnd_mode_i == FRM_RTZ);
    wire is_rdn = (rnd_mode_i == FRM_RDN);
    wire is_rup = (rnd_mode_i == FRM_RUP);
    wire is_rmm = (rnd_mode_i == FRM_RMM);

    wire rne_up = rsb_msb & (rsb_lsb | abs_value_i[0]);
    wire rdn_up = sticky_or & sign_i;
    wire rup_up = sticky_or & ~sign_i;
    wire rmm_up = rsb_msb;

    wire round_up = (is_rne & rne_up) |
                    (is_rdn & rdn_up) |
                    (is_rup & rup_up) |
                    (is_rmm & rmm_up) |
                    (~(is_rne | is_rtz | is_rdn | is_rup | is_rmm) & 1'bx);

    wire [DAT_WIDTH-1:0] inc_value = abs_value_i + 1'b1;
    assign abs_rounded_o = round_up ? inc_value : abs_value_i;

    assign exact_zero_o = (abs_value_i == 0) && (round_sticky_bits_i == 0);

    assign sign_o = (exact_zero_o && effective_subtraction_i) ? is_rdn : sign_i;

endmodule
