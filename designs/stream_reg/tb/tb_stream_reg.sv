`timescale 1ns/1ps
// tb_stream_reg.sv - valid/ready source + sink with in-order scoreboard.
module tb_stream_reg;
  localparam int WIDTH = 8;

  logic clk = 1'b0;
  logic rst_n = 1'b0;
  logic s_valid = 1'b0;
  wire  s_ready;
  logic [WIDTH-1:0] s_data = '0;
  wire  m_valid;
  logic m_ready = 1'b0;
  wire  [WIDTH-1:0] m_data;

  stream_reg     #(.WIDTH(WIDTH)) dut (.*);
  stream_reg_sva #(.WIDTH(WIDTH)) chk (.*);

  always #5 clk = ~clk;

  logic [31:0] rng;
  function automatic logic [31:0] rnd();
    rng = rng ^ (rng << 13);
    rng = rng ^ (rng >> 17);
    rng = rng ^ (rng << 5);
    return rng;
  endfunction

  logic [WIDTH-1:0] exp_q[$];
  int errors = 0;
  bit in_fire = 1'b0;

  always @(posedge clk) begin
    if (rst_n) begin
      logic [WIDTH-1:0] expd;
      // output side first: items already inside the DUT leave before new ones are queued
      if (m_valid && m_ready) begin
        if (exp_q.size() == 0) begin
          errors++;
          if (errors <= 20)
            $display("[TB_FAIL] kind=unexpected_output t=%0d msg=m_data=0x%0h with nothing outstanding",
                     $time, m_data);
        end else begin
          expd = exp_q.pop_front();
          if (m_data !== expd) begin
            errors++;
            if (errors <= 20)
              $display("[TB_FAIL] kind=data_mismatch t=%0d msg=got 0x%0h expected 0x%0h",
                       $time, m_data, expd);
          end
        end
      end
      in_fire = s_valid && s_ready;
      if (in_fire) exp_q.push_back(s_data);
    end
  end

  task automatic drive(input int vpct, input int rpct, input int n);
    for (int i = 0; i < n; i++) begin
      logic [31:0] t;
      @(negedge clk);
      if (!s_valid || in_fire) begin          // launch a new item only after the last was accepted
        t = rnd();
        s_valid = (t % 100) < vpct;
        s_data  = t[WIDTH+7:8];
      end
      t = rnd();
      m_ready = (t % 100) < rpct;
    end
  endtask

  int unsigned seed;
  initial begin
    if (!$value$plusargs("seed=%d", seed)) seed = 1;
    rng = seed ^ 32'h9E3779B9;
    if (rng == 0) rng = 32'd1;
    $dumpfile("wave.vcd");
    $dumpvars(0, tb_stream_reg);

    repeat (3) @(negedge clk);
    rst_n = 1'b1;

    drive( 90,  20, 150);   // heavy backpressure
    drive( 30,  90, 150);   // sparse source
    drive(100, 100, 100);   // full throughput
    drive( 50,  50, 200);
    // drain: stop launching new items once the in-flight one is accepted
    repeat (12) begin
      @(negedge clk);
      if (in_fire || !s_valid) s_valid = 1'b0;
      m_ready = 1'b1;
    end
    repeat (3) @(posedge clk);

    if (exp_q.size() != 0) begin
      errors++;
      $display("[TB_FAIL] kind=lost_items t=%0d msg=%0d accepted items never delivered", $time, exp_q.size());
    end
    if (errors == 0) $display("[TB_PASS] seed=%0d scoreboard clean", seed);
    else             $display("[TB_DONE] seed=%0d scoreboard_errors=%0d", seed, errors);
    $finish;
  end

  initial begin
    #2000000;
    $display("[TB_FAIL] kind=timeout t=%0d msg=watchdog expired", $time);
    $finish;
  end
endmodule
