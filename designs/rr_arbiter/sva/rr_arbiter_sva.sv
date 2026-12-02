// rr_arbiter_sva.sv - protocol and fairness checker.
module rr_arbiter_sva #(
  parameter int N = 4
) (
  input logic         clk,
  input logic         rst_n,
  input logic [N-1:0] req,
  input logic [N-1:0] grant
);
  a_onehot0: assert property (@(posedge clk) disable iff (!rst_n)
      $onehot0(grant))
    else $display("[SVA_FAIL] name=a_onehot0 t=%0d scope=%m msg=grant=%b is not one-hot-or-zero (req=%b)",
                  $time, grant, req);

  a_grant_subset_of_req: assert property (@(posedge clk) disable iff (!rst_n)
      (grant & ~req) == '0)
    else $display("[SVA_FAIL] name=a_grant_subset_of_req t=%0d scope=%m msg=grant=%b has bits without req=%b",
                  $time, grant, req);

  a_work_conserving: assert property (@(posedge clk) disable iff (!rst_n)
      (|req) |-> (|grant))
    else $display("[SVA_FAIL] name=a_work_conserving t=%0d scope=%m msg=req=%b but no grant",
                  $time, req);

  for (genvar i = 0; i < N; i++) begin : g_fair
    int wc;
    always_ff @(posedge clk or negedge rst_n) begin
      if (!rst_n)                    wc <= 0;
      else if (req[i] && !grant[i])  wc <= wc + 1;
      else                           wc <= 0;
    end
    a_no_starvation: assert property (@(posedge clk) disable iff (!rst_n)
        wc <= N-1)
      else $display("[SVA_FAIL] name=a_no_starvation t=%0d scope=%m msg=requester %0d waited %0d cycles (req=%b grant=%b)",
                    $time, i, wc, req, grant);
  end
endmodule
