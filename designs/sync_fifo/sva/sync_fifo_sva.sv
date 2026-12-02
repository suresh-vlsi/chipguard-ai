// sync_fifo_sva.sv - Spec-derived checker. Holds its own occupancy model so it is
// independent of the DUT's flags. Failures print a machine-readable [SVA_FAIL] line.
module sync_fifo_sva #(
  parameter int WIDTH = 8,
  parameter int DEPTH = 16
) (
  input logic                   clk,
  input logic                   rst_n,
  input logic                   wr_en,
  input logic [WIDTH-1:0]       wr_data,
  input logic                   rd_en,
  input logic [WIDTH-1:0]       rd_data,
  input logic                   full,
  input logic                   empty,
  input logic [$clog2(DEPTH):0] count
);
  int occ;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) occ <= 0;
    else        occ <= occ + int'(wr_en && (occ < DEPTH)) - int'(rd_en && (occ > 0));
  end

  a_count_bound: assert property (@(posedge clk) disable iff (!rst_n)
      int'(count) <= DEPTH)
    else $display("[SVA_FAIL] name=a_count_bound t=%0d scope=%m msg=count=%0d exceeds DEPTH=%0d",
                  $time, count, DEPTH);

  a_count_model: assert property (@(posedge clk) disable iff (!rst_n)
      int'(count) == occ)
    else $display("[SVA_FAIL] name=a_count_model t=%0d scope=%m msg=count=%0d but spec occupancy=%0d",
                  $time, count, occ);

  a_full_flag: assert property (@(posedge clk) disable iff (!rst_n)
      full == (occ == DEPTH))
    else $display("[SVA_FAIL] name=a_full_flag t=%0d scope=%m msg=full=%0b occupancy=%0d DEPTH=%0d",
                  $time, full, occ, DEPTH);

  a_empty_flag: assert property (@(posedge clk) disable iff (!rst_n)
      empty == (occ == 0))
    else $display("[SVA_FAIL] name=a_empty_flag t=%0d scope=%m msg=empty=%0b occupancy=%0d",
                  $time, empty, occ);

  a_not_full_and_empty: assert property (@(posedge clk) disable iff (!rst_n)
      !(full && empty))
    else $display("[SVA_FAIL] name=a_not_full_and_empty t=%0d scope=%m msg=full and empty both high",
                  $time);
endmodule
