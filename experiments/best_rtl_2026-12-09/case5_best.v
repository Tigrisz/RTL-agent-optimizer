`timescale 1ns/1ns

module verified_accu(
    input               clk         ,   
    input               rst_n       ,
    input       [7:0]   data_in     ,
    input               valid_in     ,
 
    output  reg         valid_out     ,
    output  reg [9:0]   data_out
);
    
   // phase encodes count[1:0] as: phase=0 -> count==0 ; phase=1 -> count!=0
   // We keep a 2-bit count but restructure logic to reduce mux/compare depth.
   reg  [1:0] count;
   wire       ready_add;
   wire       add_cnt;
   wire       end_cnt;
   wire       is_first;
   wire [9:0] sum_next;
   wire [9:0] data_in_ext;

   assign data_in_ext = {2'b00, data_in};
   assign ready_add   = !valid_out | valid_in;
   assign add_cnt     = ready_add;
   assign is_first    = (count == 2'd0);
   assign end_cnt     = ready_add && (&count);

   // Precompute the next accumulator value (add path) so the register input
   // mux only selects between precomputed sum and the loaded input.
   assign sum_next = data_out + data_in_ext;

   //count
   always @(posedge clk or negedge rst_n) begin
       if(!rst_n) begin
          count <= 2'd0;
       end
       else if(end_cnt) begin
          count <= 2'd0;
       end
       else if(add_cnt) begin
          count <= count + 2'd1;
       end
   end

   //data_out
   always @(posedge clk or negedge rst_n) begin
      if(!rst_n) begin
        data_out <= 10'd0;
      end
      else if (add_cnt) begin
          if (is_first)
              data_out <= data_in_ext;
          else
              data_out <= sum_next;
      end
   end

   //valid_out
   always @(posedge clk or negedge rst_n) begin
       if(!rst_n) begin
           valid_out <= 1'b0;
       end
       else if(end_cnt) begin
           valid_out <= 1'b1;
       end
       else begin
           valid_out <= 1'b0;
       end
   end  
     
endmodule
