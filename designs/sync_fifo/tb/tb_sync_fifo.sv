`timescale 1ns/1ps
// tb_sync_fifo.sv - Self-checking constrained-random testbench with a queue scoreboard.
module tb_sync_fifo;
  localparam int WIDTH = 8;
  localparam int DEPTH = 16;

  logic clk = 1'b0;
  logic rst_n = 1'b0;
  logic wr_en = 1'b0, rd_en = 1'b0;
  logic [WIDTH-1:0] wr_data = '0;
  wire  [WIDTH-1:0] rd_data;
  wire  full, empty;
  wire  [$clog2(DEPTH):0] count;

  sync_fifo     #(.WIDTH(WIDTH), .DEPTH(DEPTH)) dut (.*);
  sync_fifo_sva #(.WIDTH(WIDTH), .DEPTH(DEPTH)) chk (.*);

  always #5 clk = ~clk;

  // portable xorshift32 PRNG (seeded by +seed=N)
  logic [31:0] rng;
  function automatic logic [31:0] rnd();
    rng = rng ^ (rng << 13);
    rng = rng ^ (rng >> 17);
    rng = rng ^ (rng << 5);
    return rng;
  endfunction

  // scoreboard
  logic [WIDTH-1:0] q[$];
  int errors = 0;

  always @(posedge clk) begin
    if (rst_n) begin
      logic [WIDTH-1:0] expd;
      bit wr_acc, rd_acc;
      wr_acc = wr_en && (q.size() < DEPTH);
      rd_acc = rd_en && (q.size() > 0);
      if (rd_acc) begin
        expd = q.pop_front();
        if (rd_data !== expd) begin
          errors++;
          if (errors <= 20)
            $display("[TB_FAIL] kind=data_mismatch t=%0d msg=read 0x%0h expected 0x%0h",
                     $time, rd_data, expd);
        end
      end
      if (wr_acc) q.push_back(wr_data);
    end
  end

  task automatic drive(input int wpct, input int rpct, input int n);
    for (int i = 0; i < n; i++) begin
      logic [31:0] t;
      @(negedge clk);
      t       = rnd();
      wr_en   = (t % 100) < wpct;
      wr_data = t[WIDTH+7:8];
      t       = rnd();
      rd_en   = (t % 100) < rpct;
    end
  endtask

  int unsigned seed;
  initial begin
    if (!$value$plusargs("seed=%d", seed)) seed = 1;
    rng = seed ^ 32'h9E3779B9;
    if (rng == 0) rng = 32'd1;
    $dumpfile("wave.vcd");
    $dumpvars(0, tb_sync_fifo);

    repeat (3) @(negedge clk);
    rst_n = 1'b1;

    drive(100,   0, DEPTH + 4);   // fill + attempt overflow
    drive(  0, 100, DEPTH + 4);   // drain + attempt underflow
    drive( 50,  50, 200);
    drive( 80,  20, 200);
    drive( 20,  80, 200);
    drive(100, 100, 60);          // simultaneous read/write
    drive(  0,   0, 2);
    repeat (3) @(posedge clk);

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
