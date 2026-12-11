module hidden_fsm_ctrl (
    input  wire       clk_i,
    input  wire       rst_ni,
    input  wire       start_i,
    input  wire       ready_i,
    input  wire [7:0] len_i,
    output reg        busy_o,
    output reg        done_o,
    output reg  [7:0] rem_o
);
    localparam [1:0] IDLE = 2'd0, LOAD = 2'd1, RUN = 2'd2, FIN = 2'd3;
    reg [1:0] state;
    reg [7:0] cnt;

    wire cnt_zero = (cnt == 8'd0);
    wire run_active = (state == LOAD) | (state == RUN);
    wire step = run_active & ready_i;
    wire step_done = step & cnt_zero;
    wire step_dec = step & ~cnt_zero;

    always @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            state  <= IDLE;
            cnt    <= 8'd0;
            busy_o <= 1'b0;
            done_o <= 1'b0;
            rem_o  <= 8'd0;
        end else begin
            if (state == IDLE) begin
                done_o <= 1'b0;
                if (start_i) begin
                    state  <= LOAD;
                    busy_o <= 1'b1;
                    cnt    <= len_i;
                    rem_o  <= len_i;
                end else begin
                    busy_o <= 1'b0;
                    cnt    <= 8'd0;
                    rem_o  <= 8'd0;
                end
            end else if (run_active) begin
                done_o <= 1'b0;
                busy_o <= 1'b1;
                if (step_done) begin
                    state <= FIN;
                    cnt   <= 8'd0;
                    rem_o <= 8'd0;
                end else if (step_dec) begin
                    state <= RUN;
                    cnt   <= cnt - 8'd1;
                    rem_o <= cnt - 8'd1;
                end
            end else if (state == FIN) begin
                state  <= IDLE;
                busy_o <= 1'b0;
                done_o <= 1'b1;
                cnt    <= 8'd0;
                rem_o  <= 8'd0;
            end else begin
                state  <= IDLE;
                busy_o <= 1'b0;
                done_o <= 1'b0;
                cnt    <= 8'd0;
                rem_o  <= 8'd0;
            end
        end
    end
endmodule
