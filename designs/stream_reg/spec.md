# stream_reg specification

One-entry valid/ready pipeline register. Clock `clk`, active-low asynchronous reset `rst_n`.
Slave side: `s_valid`, `s_ready`, `s_data`. Master side: `m_valid`, `m_ready`, `m_data`.

* A transfer occurs on a clock edge when `valid && ready` on that side.
* The register holds at most one item. `m_valid` is high iff an item is held.
* `s_ready = !m_valid || m_ready` (accepts when empty, or when the held item leaves this cycle).
* Once `m_valid` is high with `m_ready` low, `m_valid` must remain high and `m_data` must stay
  stable until the item is accepted.
* Every item accepted on the slave side appears exactly once, in order, on the master side.
* After reset the register is empty.
