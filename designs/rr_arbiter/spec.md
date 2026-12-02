# rr_arbiter specification

N-way round-robin arbiter. Clock `clk`, active-low asynchronous reset `rst_n`.
Input `req[N-1:0]`, output `grant[N-1:0]` (combinational function of `req` and internal state).

* `grant` is one-hot when any `req` bit is set, and zero otherwise.
* A grant is only ever given to a requester whose `req` bit is high.
* After requester `i` is granted, the next search for a winner starts at `i+1` (wrapping) and
  the first asserted request found wins.
* After reset the search starts at requester 0.
* Fairness: a requester that holds `req` high is granted within N cycles (at most N-1 cycles of waiting).
