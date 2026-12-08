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

    wire       sticky_or;
    wire       mode_rne;
    wire       mode_rtz;
    wire       mode_rdn;
    wire       mode_rup;
    wire       mode_rmm;
    wire       mode_valid;

    wire       rne_up;
    wire       rdn_up;
    wire       rup_up;
    wire       rmm_up;

    reg        round_up;

    wire [DAT_WIDTH-1:0] inc_value;

    assign sticky_or = | round_sticky_bits_i;

    assign mode_rne = (rnd_mode_i == FRM_RNE);
    assign mode_rtz = (rnd_mode_i == FRM_RTZ);
    assign mode_rdn = (rnd_mode_i == FRM_RDN);
    assign mode_rup = (rnd_mode_i == FRM_RUP);
    assign mode_rmm = (rnd_mode_i == FRM_RMM);

    assign mode_valid = mode_rne | mode_rtz | mode_rdn | mode_rup | mode_rmm;

    assign rne_up = round_sticky_bits_i[1] &
                    (round_sticky_bits_i[0] | abs_value_i[0]);
    assign rdn_up = sticky_or & sign_i;
    assign rup_up = sticky_or & ~sign_i;
    assign rmm_up = round_sticky_bits_i[1];

    always @(*) begin
        if (mode_valid) begin
            round_up = (mode_rne & rne_up) |
                       (mode_rdn & rdn_up) |
                       (mode_rup & rup_up) |
                       (mode_rmm & rmm_up);
        end else begin
            round_up = 1'bx;
        end
    end

    assign inc_value = abs_value_i + {{(DAT_WIDTH-1){1'b0}}, 1'b1};

    assign abs_rounded_o = round_up ? inc_value : abs_value_i;

    assign exact_zero_o = (abs_value_i == 0) && (round_sticky_bits_i == 0);

    assign sign_o = (exact_zero_o && effective_subtraction_i) ? (rnd_mode_i == FRM_RDN)
                                                              : sign_i;

endmodule
