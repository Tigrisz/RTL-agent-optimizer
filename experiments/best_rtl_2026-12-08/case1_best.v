module mux2X1( in0,in1,sel,out);
input in0,in1;
input sel;
output out;
assign out=(sel)?in1:in0;
endmodule

module barrel_shifter (in, ctrl, out);
  input  [7:0] in;
  input [2:0] ctrl;
  output [7:0] out;

  // Direct 8:1 selection per output bit: out[i] = in[i+ctrl] if i+ctrl<8 else 0
  // Implemented as balanced 2-level mux tree (3 select levels) but with shared
  // decode of ctrl so critical path is shorter than 3 cascaded 8-bit banks.

  wire [7:0] s0, s1, s2, s3;
  wire [3:0] sel_lo;   // ctrl[2:1] decoded
  wire       sel_hi;

  assign sel_hi = ctrl[2];

  // Stage A: select between distance 0 and distance 4 (ctrl[2])
  // distance 0: in[i]; distance 4: in[i+4] or 0
  wire [7:0] a0, a4;
  assign a0 = in;
  assign a4 = {4'b0000, in[7:4]};

  // Stage B: distance 0/4 vs distance 2/6 (ctrl[1])
  wire [7:0] b0, b2;
  assign b0[7:2] = a0[7:2];
  assign b0[1:0] = 2'b00;
  assign b2[7:2] = a4[7:2];
  assign b2[1:0] = 2'b00;
  // Actually build proper shift-by-2 of a0 and a4
  wire [7:0] a0_s2, a4_s2;
  assign a0_s2 = {2'b00, a0[7:2]};
  assign a4_s2 = {2'b00, a4[7:2]};

  // distance 0 vs 2
  wire [7:0] c0, c2;
  assign c0 = a0;
  assign c2 = a0_s2;
  // distance 4 vs 6
  wire [7:0] c4, c6;
  assign c4 = a4;
  assign c6 = a4_s2;

  // Stage C: ctrl[0] selects distance +1
  // out[i] = selected[i+1] if ctrl[0] else selected[i], with zero-fill
  function [7:0] shift1;
    input [7:0] v;
    begin
      shift1 = {1'b0, v[7:1]};
    end
  endfunction

  wire [7:0] d0, d2, d4, d6;
  assign d0 = ctrl[0] ? shift1(c0) : c0;
  assign d2 = ctrl[0] ? shift1(c2) : c2;
  assign d4 = ctrl[0] ? shift1(c4) : c4;
  assign d6 = ctrl[0] ? shift1(c6) : c6;

  // Final select by ctrl[2:1]
  wire [7:0] e0, e1;
  assign e0 = ctrl[1] ? d2 : d0;
  assign e1 = ctrl[1] ? d6 : d4;
  assign out = ctrl[2] ? e1 : e0;

endmodule
