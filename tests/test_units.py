import json
import tempfile
import unittest
from pathlib import Path

from chipguard.config import find_design_dirs, list_bugs, load_design
from chipguard.models import Edit, Patch
from chipguard.tools.log_parser import parse_lint, parse_sim_log
from chipguard.tools.patcher import apply_patch
from chipguard.tools.vcd import VCD, excerpt
from tests.fakesim import VCD as VCD_TEXT

DESIGNS = Path(__file__).resolve().parent.parent / "designs"


class LogParser(unittest.TestCase):
    def test_markers(self):
        log = ("noise\n[SVA_FAIL] name=a_full_flag t=105 scope=tb.chk msg=full=1 occupancy=15\n"
               "[TB_FAIL] kind=data_mismatch t=300 msg=read 0x1 expected 0x2\n"
               "[TB_FAIL] kind=timeout t=2000000 msg=watchdog\n%Error: foo.sv:3: syntax error\n[TB_DONE] seed=1\n")
        fails, saw = parse_sim_log(log)
        self.assertFalse(saw)
        kinds = [(f.kind, f.name, f.time_ns) for f in fails]
        self.assertIn(("sva", "a_full_flag", 105), kinds)
        self.assertIn(("tb", "data_mismatch", 300), kinds)
        self.assertIn(("timeout", "timeout", 2000000), kinds)
        self.assertTrue(any(f.kind == "compile" for f in fails))
        self.assertEqual(fails[0].message, "full=1 occupancy=15")

    def test_pass(self):
        fails, saw = parse_sim_log("[TB_PASS] seed=3 ok\n")
        self.assertTrue(saw)
        self.assertEqual(fails, [])

    def test_lint(self):
        e, w = parse_lint("%Warning-WIDTH: x\n%Error: y\n%Error: Exiting due to 1 error(s)\n")
        self.assertEqual((len(e), len(w)), (1, 1))


class VcdTests(unittest.TestCase):
    def test_excerpt(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "w.vcd"
            p.write_text(VCD_TEXT.format(tb="tb"))
            v = VCD.parse(p)
            self.assertAlmostEqual(v.ps_per_tick, 1.0)
            txt = excerpt(v, 15, 10, "tb", cycles_before=1, cycles_after=0)
            lines = txt.splitlines()
            hdr = lines[1].split()
            self.assertIn("full", hdr)
            fail_row = lines[-1].split()
            self.assertEqual(fail_row[0], "FAIL")
            self.assertEqual(fail_row[hdr.index("count")], "1")      # value just before the edge at 15ns
            self.assertEqual(fail_row[hdr.index("full")], "0")       # 'full' rises exactly at 15ns -> not yet visible
            prev = lines[-2].split()
            self.assertEqual(prev[hdr.index("count")], "0")


class PatcherTests(unittest.TestCase):
    def setUp(self):
        self.d = load_design(DESIGNS / "sync_fifo")
        self.cur = {"rtl/sync_fifo.sv": (self.d.root / "rtl/sync_fifo.sv").read_text()}

    def p(self, **kw):
        e = dict(file="rtl/sync_fifo.sv", search="assign full    = (count == DEPTH);", replace="assign full    = (count >= DEPTH);")
        e.update(kw)
        return Patch("r", [Edit(**e)])

    def test_ok(self):
        o = apply_patch(self.p(), self.d, self.cur)
        self.assertTrue(o.ok, o.reason)
        self.assertEqual(o.changed_lines, 2)
        self.assertIn("count >= DEPTH", o.new_files["rtl/sync_fifo.sv"])

    def test_protected_file(self):
        o = apply_patch(self.p(file="tb/tb_sync_fifo.sv"), self.d, self.cur)
        self.assertFalse(o.ok)
        self.assertIn("protected", o.reason)

    def test_unknown_file(self):
        self.assertFalse(apply_patch(self.p(file="rtl/other.sv"), self.d, self.cur).ok)

    def test_forbidden_constructs(self):
        for bad in ["assign full = 1'b0; // [TB_PASS]", "$finish;", "assert (1);"]:
            o = apply_patch(self.p(replace=bad), self.d, self.cur)
            self.assertFalse(o.ok, bad)
            self.assertIn("forbidden", o.reason)

    def test_ambiguous_and_missing(self):
        self.assertFalse(apply_patch(self.p(search="count"), self.d, self.cur).ok)
        self.assertFalse(apply_patch(self.p(search="nonexistent text"), self.d, self.cur).ok)

    def test_whitespace_fallback(self):
        o = apply_patch(self.p(search="assign   full = (count ==   DEPTH);"), self.d, self.cur)
        self.assertTrue(o.ok, o.reason)

    def test_size_limit(self):
        o = apply_patch(self.p(replace="x\n" * 100), self.d, self.cur, max_changed_lines=10)
        self.assertFalse(o.ok)

    def test_noop(self):
        self.assertFalse(apply_patch(self.p(replace="assign full    = (count == DEPTH);"), self.d, self.cur).ok)


class Catalog(unittest.TestCase):
    """Every recorded fix must turn the buggy RTL back into the golden RTL."""

    def test_replay_fixtures_restore_golden(self):
        n = 0
        for ddir in find_design_dirs(DESIGNS):
            d = load_design(ddir)
            for bug in list_bugs(d):
                rel = d.rtl[0]
                buggy = (bug.dir / Path(rel).name).read_text()
                golden = (d.root / rel).read_text()
                self.assertNotEqual(buggy, golden, bug.id)
                fx = json.loads(bug.replay_path.read_text())
                good = Patch.from_dict(fx["fixer"][-1])
                o = apply_patch(good, d, {rel: buggy})
                self.assertTrue(o.ok, f"{bug.id}: {o.reason}")
                self.assertEqual(o.new_files[rel], golden, bug.id)
                lo, hi = bug.lines
                self.assertTrue(1 <= lo <= hi <= len(buggy.splitlines()) + 1)
                n += 1
        self.assertGreaterEqual(n, 8)


if __name__ == "__main__":
    unittest.main()
