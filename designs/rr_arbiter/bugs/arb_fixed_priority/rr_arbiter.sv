// rr_arbiter.sv - N-way round-robin arbiter, combinational grant.
module rr_arbiter #(
  parameter int N = 4
) (
  input  logic         clk,
  input  logic         rst_n,
  input  logic [N-1:0] req,
  output logic [N-1:0] grant
);
  localparam int IW = $clog2(N);

  logic [IW-1:0] last;                 // index granted most recently

  always_comb begin
    int   idx;
    logic found;
    grant = '0;
    found = 1'b0;
    for (int i = 1; i <= N; i++) begin
      idx = (int'(last) + i) % N;
      if (req[idx] && !found) begin
        grant[idx] = 1'b1;
        found      = 1'b1;
      end
    end
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      last <= IW'(N-1);
    end else begin
      for (int j = 0; j < N; j++) begin
        if (grant[j]) last <= IW'(N-1);
      end
    end
  end
endmodule
