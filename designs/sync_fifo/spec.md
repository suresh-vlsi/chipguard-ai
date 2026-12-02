# sync_fifo specification

Synchronous FIFO, single clock `clk`, active-low asynchronous reset `rst_n`.
Parameters: `WIDTH` (data bits), `DEPTH` (power of two).

* A write is **accepted** on a rising clock edge when `wr_en` is high and the FIFO is not full.
  A write attempted while full is ignored (no data corruption, no count change).
* A read is **accepted** on a rising clock edge when `rd_en` is high and the FIFO is not empty.
  A read attempted while empty is ignored.
* Read data is first-word-fall-through: `rd_data` always shows the oldest stored word.
  It is consumed on an accepted read.
* Reads and writes may be accepted in the same cycle.
* `count` is the exact number of stored words (0..DEPTH).
* `full` is high iff `count == DEPTH`; `empty` is high iff `count == 0`.
* After reset the FIFO is empty.
