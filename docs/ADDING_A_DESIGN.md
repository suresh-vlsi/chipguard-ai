# Adding your own design

1. Create `designs/<name>/` with `rtl/`, `tb/`, `sva/` and a `spec.md` (the spec is the agent's source of truth -
   write it as precise, testable statements).
2. Add `design.toml`:

```toml
name = "my_block"
top = "my_block"          # DUT module (used for lint)
tb_top = "tb_my_block"    # simulation top
clk_period_ns = 10
rtl  = ["rtl/my_block.sv"]
tb   = ["tb/tb_my_block.sv"]
sva  = ["sva/my_block_sva.sv"]
spec = "spec.md"
```

3. Testbench contract (what the tooling relies on):
   * read the seed with `$value$plusargs("seed=%d", seed)` and use your own PRNG so runs are reproducible on any simulator
   * `$dumpfile("wave.vcd"); $dumpvars(0, <tb_top>);`
   * print `[TB_FAIL] kind=<kind> t=<ns> msg=<text>` for scoreboard errors, and exactly one `[TB_PASS] ...` at the end
     of a clean run, then `$finish`
   * add a watchdog that prints `[TB_FAIL] kind=timeout ...`
4. SVA contract: one checker module instantiated in the TB. On failure print
   `[SVA_FAIL] name=<assertion> t=<ns> scope=%m msg=<text>` (use `$display` in the `else` branch, `$time` for `t`).
   Keep the message free of newlines; put `msg=` last.
5. Check it: `chipguard verify designs/my_block` must pass on the golden RTL.
6. Bugs: either drop buggy RTL into `designs/my_block/bugs/<id>/<file>.sv` with a `bug.toml`
   (`id`, `title`, `category`, `file`, `lines=[a,b]`) and a `replay.json` (optional, for offline runs), or add entries to
   `scripts/make_bugs.py`. Then `chipguard fix designs/my_block --bug <id>` or point `--rtl` at any buggy file whose name
   matches an RTL file in `design.toml`.

Categories accepted by the diagnosis schema: `flag_logic`, `counter_logic`, `handshake_protocol`,
`arbitration_logic`, `reset_value`, `data_path`, `other` (edit `models.ROOT_CAUSE_CATEGORIES` and
`agents/toolbox.py` to extend).
