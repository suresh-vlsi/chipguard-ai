`timescale 1ns/1ps
// tb_rr_arbiter.sv - random + directed stimulus with a cycle-accurate reference model.
module tb_rr_arbiter;
  localparam int N = 4;

  logic clk = 1'b0;
  logic rst_n = 1'b0;
  logic [N-1:0] req = '0;
  wire  [N-1:0] grant;

  rr_arbiter     #(.N(N)) dut (.*);
  rr_arbiter_sva #(.N(N)) chk (.*);

  always #5 clk = ~clk;

  logic [31:0] rng;
  function automatic logic [31:0] rnd();
    rng = rng ^ (rng << 13);
    rng = rng ^ (rng >> 17);
    rng = rng ^ (rng << 5);
    return rng;
  endfunction

  function automatic logic [N-1:0] model(input logic [N-1:0] r, input int last);
    logic [N-1:0] g;
    bit found;
    int idx;
    g = '0;
    found = 1'b0;
    for (int i = 1; i <= N; i++) begin
      idx = (last + i) % N;
      if (r[idx] && !found) begin
        g[idx] = 1'b1;
        found  = 1'b1;
      end
    end
    return g;
  endfunction

  int errors = 0;
  int last_m = N - 1;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      last_m = N - 1;
    end else begin
      logic [N-1:0] expd;
      expd = model(req, last_m);
      if (grant !== expd) begin
        errors++;
        if (errors <= 20)
          $display("[TB_FAIL] kind=grant_mismatch t=%0d msg=req=%b grant=%b expected=%b",
                   $time, req, grant, expd);
      end
      for (int j = 0; j < N; j++) if (expd[j]) last_m = j;
    end
  end

  task automatic drive_density(input int pct, input int n);
    for (int i = 0; i < n; i++) begin
      @(negedge clk);
      for (int b = 0; b < N; b++) begin
        logic [31:0] u;
        u = rnd();
        req[b] = (u % 100) < pct;
      end
    end
  endtask

  int unsigned seed;
  initial begin
    if (!$value$plusargs("seed=%d", seed)) seed = 1;
    rng = seed ^ 32'h9E3779B9;
    if (rng == 0) rng = 32'd1;
    $dumpfile("wave.vcd");
    $dumpvars(0, tb_rr_arbiter);

    repeat (3) @(negedge clk);
    rst_n = 1'b1;
    req   = '1;                           // everyone requests right after reset
    repeat (40) @(negedge clk);           // sustained contention (starvation test)

    drive_density(50, 150);
    drive_density(15, 100);
    for (int k = 0; k < N; k++) begin     // single requester sweep
      @(negedge clk);
      req = '0;
      req[k] = 1'b1;
      repeat (3) @(negedge clk);
    end
    drive_density(70, 150);
    @(negedge clk); req = '0;
    repeat (3) @(posedge clk);

    if (errors == 0) $display("[TB_PASS] seed=%0d reference model matched", seed);
    else             $display("[TB_DONE] seed=%0d model_mismatches=%0d", seed, errors);
    $finish;
  end

  initial begin
    #2000000;
    $display("[TB_FAIL] kind=timeout t=%0d msg=watchdog expired", $time);
    $finish;
  end
endmodule
