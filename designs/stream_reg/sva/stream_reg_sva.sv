// stream_reg_sva.sv - valid/ready protocol checker with an occupancy model.
module stream_reg_sva #(
  parameter int WIDTH = 8
) (
  input logic             clk,
  input logic             rst_n,
  input logic             s_valid,
  input logic             s_ready,
  input logic [WIDTH-1:0] s_data,
  input logic             m_valid,
  input logic             m_ready,
  input logic [WIDTH-1:0] m_data
);
  int occ;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) occ <= 0;
    else        occ <= occ + int'(s_valid && s_ready) - int'(m_valid && m_ready);
  end

  a_ready_def: assert property (@(posedge clk) disable iff (!rst_n)
      s_ready == (!m_valid || m_ready))
    else $display("[SVA_FAIL] name=a_ready_def t=%0d scope=%m msg=s_ready=%0b m_valid=%0b m_ready=%0b",
                  $time, s_ready, m_valid, m_ready);

  a_hold_until_accept: assert property (@(posedge clk) disable iff (!rst_n)
      (m_valid && !m_ready) |=> (m_valid && $stable(m_data)))
    else $display("[SVA_FAIL] name=a_hold_until_accept t=%0d scope=%m msg=output changed or dropped while stalled (m_valid=%0b m_data=0x%0h)",
                  $time, m_valid, m_data);

  a_valid_matches_occupancy: assert property (@(posedge clk) disable iff (!rst_n)
      m_valid == (occ == 1))
    else $display("[SVA_FAIL] name=a_valid_matches_occupancy t=%0d scope=%m msg=m_valid=%0b but accepted-minus-delivered=%0d",
                  $time, m_valid, occ);
endmodule
