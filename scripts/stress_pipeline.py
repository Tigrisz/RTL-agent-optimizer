"""Extra differential test for asynchronous reset and bubbles on the upstream adder."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from scripts.run_opti_demo import ROOT, checked_source

TB = """
module tb;
  reg clk=0, rst_n=1, en=0;
  reg [63:0] a=0,b=0;
  wire [64:0] ref_sum, got_sum;
  wire ref_valid, got_valid;
  gold_dut g(clk,rst_n,en,a,b,ref_sum,ref_valid);
  verified_adder_64bit d(clk,rst_n,en,a,b,got_sum,got_valid);
  integer i;
  task check;
    begin
      if ({ref_valid,ref_sum} !== {got_valid,got_sum})
        $fatal(1,"mismatch at cycle %0d",i);
    end
  endtask
  initial begin
    #1 rst_n=0; #1; check; rst_n=1;
    for(i=0;i<20000;i=i+1) begin
      a={$random,$random}; b={$random,$random};
      if(i%31==0) begin a=~64'b0; b=1; end
      en=(i%127<16) ? 0 : (i%127<32) ? 1 : $random;
      if(i%47==0) begin #1 rst_n=0; #1; check; rst_n=1; end
      if(i%103==0) rst_n=0;
      #3 clk=1; #1; check; #3 clk=0; #1 rst_n=1;
    end
    $display("PASS 20000 cycles, including bubbles, carry overflow and midstream resets");
    $finish;
  end
endmodule
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate",type=Path)
    parser.add_argument("out",type=Path)
    args = parser.parse_args()
    upstream = ROOT.parent/"opti-upstream"
    manifest = json.loads((ROOT/"configs/public_cases_manifest.json").read_text())
    checked_source(upstream,manifest["source_commit"])
    cfg = next(c for c in manifest["cases"] if c["top"]=="verified_adder_64bit")
    src = (upstream/cfg["rtl_relpath"]).read_text()
    args.out.mkdir(parents=True)
    tb = args.out/"compare.v"
    tb.write_text(src.replace("module "+cfg["top"], "module gold_dut",1)+"\n"+TB)
    exe = args.out/"compare.vvp"
    subprocess.run([os.environ["IVERILOG_BIN"],"-g2012","-s","tb","-o",exe,tb,args.candidate],check=True)
    result = subprocess.check_output([os.environ["VVP_BIN"],exe],text=True,timeout=60)
    (args.out/"stress.log").write_text(result)
    print(result)


if __name__ == "__main__":
    main()
