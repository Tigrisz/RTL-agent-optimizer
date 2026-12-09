module barrel_shifter (in, ctrl, out);
  input  [7:0] in;
  input [2:0] ctrl;
  output [7:0] out;

  wire [7:0] s1, s2;

  // Stage 1: shift by 1 if ctrl[0]
  assign s1 = ctrl[0] ? {1'b0, in[7:1]} : in;

  // Stage 2: shift by 2 if ctrl[1]
  assign s2 = ctrl[1] ? {2'b00, s1[7:2]} : s1;

  // Stage 3: shift by 4 if ctrl[2]
  assign out = ctrl[2] ? {4'b0000, s2[7:4]} : s2;

endmodule

module mux2X1( in0,in1,sel,out);
input in0,in1;
input sel;
output out;
assign out=(sel)?in1:in0;
endmodule
