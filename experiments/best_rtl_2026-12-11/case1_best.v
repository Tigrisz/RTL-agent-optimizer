module barrel_shifter (in, ctrl, out);
  input  [7:0] in;
  input [2:0] ctrl;
  output [7:0] out;

  wire [7:0] s1, s2;

  assign s1[7] = ctrl[0] ? 1'b0 : in[7];
  assign s1[6] = ctrl[0] ? in[7] : in[6];
  assign s1[5] = ctrl[0] ? in[6] : in[5];
  assign s1[4] = ctrl[0] ? in[5] : in[4];
  assign s1[3] = ctrl[0] ? in[4] : in[3];
  assign s1[2] = ctrl[0] ? in[3] : in[2];
  assign s1[1] = ctrl[0] ? in[2] : in[1];
  assign s1[0] = ctrl[0] ? in[1] : in[0];

  assign s2[7] = ctrl[1] ? 1'b0 : s1[7];
  assign s2[6] = ctrl[1] ? 1'b0 : s1[6];
  assign s2[5] = ctrl[1] ? s1[7] : s1[5];
  assign s2[4] = ctrl[1] ? s1[6] : s1[4];
  assign s2[3] = ctrl[1] ? s1[5] : s1[3];
  assign s2[2] = ctrl[1] ? s1[4] : s1[2];
  assign s2[1] = ctrl[1] ? s1[3] : s1[1];
  assign s2[0] = ctrl[1] ? s1[2] : s1[0];

  assign out[7] = ctrl[2] ? 1'b0 : s2[7];
  assign out[6] = ctrl[2] ? 1'b0 : s2[6];
  assign out[5] = ctrl[2] ? 1'b0 : s2[5];
  assign out[4] = ctrl[2] ? 1'b0 : s2[4];
  assign out[3] = ctrl[2] ? s2[7] : s2[3];
  assign out[2] = ctrl[2] ? s2[6] : s2[2];
  assign out[1] = ctrl[2] ? s2[5] : s2[1];
  assign out[0] = ctrl[2] ? s2[4] : s2[0];

endmodule
