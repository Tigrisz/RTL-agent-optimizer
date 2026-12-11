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

    localparam HALF = DAT_WIDTH/2;

    wire sticky_or;
    assign sticky_or = |round_sticky_bits_i;

    // One-hot mode decode
    wire m_rne = (rnd_mode_i == FRM_RNE);
    wire m_rtz = (rnd_mode_i == FRM_RTZ);
    wire m_rdn = (rnd_mode_i == FRM_RDN);
    wire m_rup = (rnd_mode_i == FRM_RUP);
    wire m_rmm = (rnd_mode_i == FRM_RMM);
    wire m_valid = m_rne | m_rtz | m_rdn | m_rup | m_rmm;

    wire rne_up = round_sticky_bits_i[1] & (round_sticky_bits_i[0] | abs_value_i[0]);
    wire rdn_up = sticky_or & sign_i;
    wire rup_up = sticky_or & ~sign_i;
    wire rmm_up = round_sticky_bits_i[1];

    wire round_up = (m_rne & rne_up) | (m_rdn & rdn_up) | (m_rup & rup_up) | (m_rmm & rmm_up);
    wire round_up_x = ~m_valid;

    // Carry-select incrementer split into two halves
    wire [HALF-1:0]        lo = abs_value_i[HALF-1:0];
    wire [DAT_WIDTH-HALF-1:0] hi = abs_value_i[DAT_WIDTH-1:HALF];

    wire [HALF-1:0] lo_inc = lo + {{(HALF-1){1'b0}}, 1'b1};
    wire [DAT_WIDTH-HALF-1:0] hi_inc = hi + {{(DAT_WIDTH-HALF-1){1'b0}}, 1'b1};

    wire lo_carry = &lo;
    wire [DAT_WIDTH-HALF-1:0] hi_sel = lo_carry ? hi_inc : hi;

    wire [DAT_WIDTH-1:0] inc_value = {hi_sel, lo_inc};

    assign abs_rounded_o = round_up_x ? {DAT_WIDTH{1'bx}}
                         : round_up   ? inc_value
                         : abs_value_i;

    assign exact_zero_o = (abs_value_i == {DAT_WIDTH{1'b0}}) && (round_sticky_bits_i == 2'b00);

    assign sign_o = (exact_zero_o && effective_subtraction_i) ? (rnd_mode_i == FRM_RDN)
                                                              : sign_i;

endmodule
