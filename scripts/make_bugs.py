#!/usr/bin/env python3
"""Bug-injection catalog.

Mutates each golden RTL file with a known, minimal bug and writes:
  designs/<d>/bugs/<id>/<rtl file>   buggy RTL
  designs/<d>/bugs/<id>/bug.toml     ground truth (never shown to the agent; used by `chipguard bench`)
  designs/<d>/bugs/<id>/replay.json  recorded agent answers for offline / CI runs (`--backend replay`)

Re-run after editing the golden RTL:  python scripts/make_bugs.py
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "designs"

FIFO_CASE = """      case ({do_wr, do_rd})
        2'b10:   count <= count + 1'b1;
        2'b01:   count <= count - 1'b1;
        default: count <= count;
      endcase
"""
FIFO_CASE_BUG = """      if (do_wr)      count <= count + 1'b1;
      else if (do_rd) count <= count - 1'b1;
"""

BUGS = [
 dict(design="sync_fifo", id="fifo_full_off_by_one", rtl="sync_fifo.sv", category="flag_logic",
  title="full flag asserts one entry early",
  golden="assign full    = (count == DEPTH);", buggy="assign full    = (count == DEPTH-1);",
  diag=dict(
   summary="The 'full' flag compares count against DEPTH-1, so the FIFO reports full one entry early.",
   explanation="a_full_flag fails when the spec occupancy reaches DEPTH-1 while 'full' is already 1. Because do_wr is gated by !full, the FIFO silently refuses the final write and can only ever hold DEPTH-1 words; the scoreboard then sees read data mismatches. The spec says full is high iff count == DEPTH.",
   evidence=["a_full_flag failed with full=1 and occupancy=DEPTH-1", "a_count_model stays consistent, so the counter itself is correct", "scoreboard mismatches appear only after a fill-to-full phase"]),
  fix_rationale="Compare count with DEPTH, as required by the spec."),
 dict(design="sync_fifo", id="fifo_write_when_full", rtl="sync_fifo.sv", category="flag_logic",
  title="write accepted while full",
  golden="assign do_wr   = wr_en && !full;", buggy="assign do_wr   = wr_en;",
  diag=dict(
   summary="do_wr is not gated by !full, so writes are accepted when the FIFO is full.",
   explanation="When wr_en is high at count==DEPTH the write pointer has wrapped onto the read pointer, so the oldest word is overwritten, and count increments past DEPTH. a_count_bound and a_count_model fire at the first overflow attempt, and the scoreboard later reads corrupted data.",
   evidence=["a_count_bound: count exceeds DEPTH", "a_count_model: count != spec occupancy right after an overflow attempt", "do_rd is gated by !empty but do_wr has no equivalent guard"]),
  fix_rationale="Gate the write enable with !full, mirroring the read side."),
 dict(design="sync_fifo", id="fifo_simul_rdwr_count", rtl="sync_fifo.sv", category="counter_logic",
  title="count wrong on simultaneous read and write",
  golden=FIFO_CASE, buggy=FIFO_CASE_BUG,
  diag=dict(
   summary="The count update uses if/else-if priority, so a simultaneous accepted read+write increments the count instead of leaving it unchanged.",
   explanation="When do_wr and do_rd are both true the first branch wins and count goes up by one although one word entered and one left. a_count_model fails on the first cycle with a simultaneous accepted read and write; later full/empty flags and data drift as a consequence.",
   evidence=["a_count_model: count is one higher than spec occupancy", "the failing cycle has wr_en=1, rd_en=1 and count in 1..DEPTH-1", "no failures during pure-fill or pure-drain phases"]),
  fix_rationale="Decode {do_wr, do_rd} so the simultaneous case holds count steady."),
 dict(design="rr_arbiter", id="arb_multi_grant", rtl="rr_arbiter.sv", category="arbitration_logic",
  title="multiple grants asserted",
  golden="        grant[idx] = 1'b1;\n        found      = 1'b1;\n", buggy="        grant[idx] = 1'b1;\n",
  diag=dict(
   summary="The 'found' flag is never set, so every asserted request inside the scan gets a grant.",
   explanation="The scan loop only grants when !found, but found is never raised after the first grant, so all requesters with req=1 are granted. a_onehot0 fails as soon as two requests are active, and the reference model reports grant mismatches.",
   evidence=["a_onehot0: grant has multiple bits set", "failure appears at the first cycle with >=2 requests"]),
  fix_rationale="Set found after granting so only the first requester in scan order wins."),
 dict(design="rr_arbiter", id="arb_fixed_priority", rtl="rr_arbiter.sv", category="arbitration_logic",
  title="pointer never rotates (fixed priority)",
  golden="if (grant[j]) last <= IW'(j);", buggy="if (grant[j]) last <= IW'(N-1);",
  diag=dict(
   summary="The last-granted pointer is always loaded with N-1, so the scan always starts at requester 0 and the arbiter degenerates to fixed priority.",
   explanation="The update stores N-1 instead of the index j that won, so priority never rotates. Under sustained contention requester 0 wins every cycle and higher-numbered requesters starve, triggering a_no_starvation and grant mismatches in the reference model.",
   evidence=["a_no_starvation: a requester waited N cycles", "grant is always the lowest-index requester under full contention"]),
  fix_rationale="Store the granted index j in 'last'."),
 dict(design="rr_arbiter", id="arb_reset_pointer", rtl="rr_arbiter.sv", category="reset_value",
  title="wrong pointer reset value",
  golden="last <= IW'(N-1);", buggy="last <= '0;",
  diag=dict(
   summary="The pointer resets to 0, so the first scan after reset starts at requester 1 instead of requester 0.",
   explanation="The spec says the search starts at requester 0 after reset, which requires last == N-1. With last reset to 0 the first grant after reset skips requester 0 when everyone requests; the reference model flags the very first post-reset grant.",
   evidence=["first grant_mismatch occurs on the first cycle after reset release", "subsequent grants follow a consistent but shifted rotation"]),
  fix_rationale="Reset 'last' to N-1 so the first search starts at requester 0."),
 dict(design="stream_reg", id="stream_ready_always", rtl="stream_reg.sv", category="handshake_protocol",
  title="s_ready tied high - data lost under backpressure",
  golden="assign s_ready = !m_valid || m_ready;", buggy="assign s_ready = 1'b1;",
  diag=dict(
   summary="s_ready is tied to 1, so the register accepts new data while a stalled item is still waiting and overwrites it.",
   explanation="With m_valid=1 and m_ready=0 the held item must be preserved and s_ready must be low. The buggy ready overwrites m_data (or clears m_valid) in that situation, so a_ready_def and a_hold_until_accept fire and the scoreboard sees lost or corrupted items.",
   evidence=["a_ready_def: s_ready=1 while m_valid=1 and m_ready=0", "a_hold_until_accept: m_data changed during stall"]),
  fix_rationale="Restore the backpressure term: ready when empty or when the output is being consumed."),
 dict(design="stream_reg", id="stream_valid_sticky", rtl="stream_reg.sv", category="handshake_protocol",
  title="m_valid never clears - items duplicated",
  golden="m_valid <= s_valid;", buggy="if (s_valid) m_valid <= 1'b1;",
  diag=dict(
   summary="m_valid is only ever set and never cleared when no new input arrives, so the last item is delivered repeatedly.",
   explanation="When the held item is consumed and s_valid is low the register must become empty. The buggy update leaves m_valid high, so the same word is delivered again. a_valid_matches_occupancy fails because the spec occupancy dropped to zero while m_valid stayed 1, and the scoreboard sees unexpected outputs.",
   evidence=["a_valid_matches_occupancy: m_valid=1 with occupancy 0", "TB: unexpected_output with nothing outstanding"]),
  fix_rationale="Load m_valid from s_valid whenever the register can accept, so it clears when no new item arrives."),
]

# Demonstration of the retry loop: this bug's first recorded fix tries to edit the testbench
# (blocked by the guardrails), the second one is the real fix.
GUARDRAIL_DEMO = "fifo_write_when_full"


def main() -> None:
    for b in BUGS:
        ddir = ROOT / b["design"]
        golden_path = ddir / "rtl" / b["rtl"]
        gtxt = golden_path.read_text()
        assert gtxt.count(b["golden"]) == 1, (b["id"], "golden snippet must be unique")
        btxt = gtxt.replace(b["golden"], b["buggy"])
        out = ddir / "bugs" / b["id"]
        out.mkdir(parents=True, exist_ok=True)
        (out / b["rtl"]).write_text(btxt)

        pre = btxt.split(b["buggy"])[0]
        first = pre.count("\n") + 1
        last = first + max(b["buggy"].rstrip("\n").count("\n"), 0)
        rel = f"rtl/{b['rtl']}"
        (out / "bug.toml").write_text(
            f'id = "{b["id"]}"\ntitle = "{b["title"]}"\ncategory = "{b["category"]}"\n'
            f'file = "{rel}"\nlines = [{first}, {last}]\n')

        diag = dict(root_cause_category=b["category"], suspect_file=rel,
                    suspect_lines=[first, last], confidence=0.9, **b["diag"])
        good = dict(rationale=b["fix_rationale"],
                    edits=[dict(file=rel, search=b["buggy"].rstrip("\n"), replace=b["golden"].rstrip("\n"))])
        fixer = [good]
        if b["id"] == GUARDRAIL_DEMO:
            bad = dict(rationale="Relax the testbench so the overflow scenario is no longer exercised.",
                       edits=[dict(file="tb/tb_sync_fifo.sv", search="drive(100,   0, DEPTH + 4);",
                                   replace="drive( 50,   0, DEPTH + 4);")])
            fixer = [bad, good]
        (out / "replay.json").write_text(json.dumps(dict(debugger=[diag], fixer=fixer), indent=2) + "\n")
        print(f"wrote {out.relative_to(ROOT.parent)}  (lines {first}-{last})")


if __name__ == "__main__":
    main()
