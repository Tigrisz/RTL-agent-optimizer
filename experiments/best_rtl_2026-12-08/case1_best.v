module barrel_shifter (in, ctrl, out);
  input  [7:0] in;
  input [2:0] ctrl;
  output [7:0] out;

  wire [7:0] s0, s1, s2, s3;
  wire [7:0] lo;
  wire [7:0] hi;

  assign s0 = in;
  assign s1 = {1'b0, in[7:1]};
  assign s2 = {2'b00, in[7:2]};
  assign s3 = {3'b000, in[7:3]};

  // stage 1: shift by ctrl[1:0] (0..3)
  mux2X1 m00 (s0[0], s1[0], ctrl[0], t0_0);
  mux2X1 m01 (s2[0], s3[0], ctrl[0], t1_0);
  mux2X1 m02 (t0_0, t1_0, ctrl[1], lo[0]);
  mux2X1 m10 (s0[1], s1[1], ctrl[0], t0_1);
  mux2X1 m11 (s2[1], s3[1], ctrl[0], t1_1);
  mux2X1 m12 (t0_1, t1_1, ctrl[1], lo[1]);
  mux2X1 m20 (s0[2], s1[2], ctrl[0], t0_2);
  mux2X1 m21 (s2[2], s3[2], ctrl[0], t1_2);
  mux2X1 m22 (t0_2, t1_2, ctrl[1], lo[2]);
  mux2X1 m30 (s0[3], s1[3], ctrl[0], t0_3);
  mux2X1 m31 (s2[3], s3[3], ctrl[0], t1_3);
  mux2X1 m32 (t0_3, t1_3, ctrl[1], lo[3]);
  mux2X1 m40 (s0[4], s1[4], ctrl[0], t0_4);
  mux2X1 m41 (s2[4], s3[4], ctrl[0], t1_4);
  mux2X1 m42 (t0_4, t1_4, ctrl[1], lo[4]);
  mux2X1 m50 (s0[5], s1[5], ctrl[0], t0_5);
  mux2X1 m51 (s2[5], s3[5], ctrl[0], t1_5);
  mux2X1 m52 (t0_5, t1_5, ctrl[1], lo[5]);
  mux2X1 m60 (s0[6], s1[6], ctrl[0], t0_6);
  mux2X1 m61 (s2[6], s3[6], ctrl[0], t1_6);
  mux2X1 m62 (t0_6, t1_6, ctrl[1], lo[6]);
  mux2X1 m70 (s0[7], s1[7], ctrl[0], t0_7);
  mux2X1 m71 (s2[7], s3[7], ctrl[0], t1_7);
  mux2X1 m72 (t0_7, t1_7, ctrl[1], lo[7]);

  // stage 2: shift by 4 if ctrl[2]
  assign hi = {4'b0000, lo[7:4]};

  mux2X1 n0 (lo[0], hi[0], ctrl[2], out[0]);
  mux2X1 n1 (lo[1], hi[1], ctrl[2], out[1]);
  mux2X1 n2 (lo[2], hi[2], ctrl[2], out[2]);
  mux2X1 n3 (lo[3], hi[3], ctrl[2], out[3]);
  mux2X1 n4 (lo[4], hi[4], ctrl[2], out[4]);
  mux2X1 n5 (lo[5], hi[5], ctrl[2], out[5]);
  mux2X1 n6 (lo[6], hi[6], ctrl[2], out[6]);
  mux2X1 n7 (lo[7], hi[7], ctrl[2], out[7]);

endmodule

module mux2X1( in0,in1,sel,out);
input in0,in1;
input sel;
output out;
assign out=(sel)?in1:in0;
endmodule
