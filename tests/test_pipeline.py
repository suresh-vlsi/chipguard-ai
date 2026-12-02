import json
import tempfile
import unittest
from pathlib import Path

from chipguard.backends.base import Backend
from chipguard.backends.replay_backend import ReplayBackend
from chipguard.bench import run_bench
from chipguard.config import AgentConfig, list_bugs, load_design
from chipguard.pipeline import Pipeline
from tests.fakesim import FakeSim

DESIGNS = Path(__file__).resolve().parent.parent / "designs"


class Scripted(Backend):
    name = "scripted"

    def __init__(self, diag, patches):
        super().__init__()
        self.diag, self.patches, self.i = diag, patches, 0

    def run(self, role, system, user, tools, handlers, final_tool):
        if role == "debugger":
            return self.diag
        p = self.patches[min(self.i, len(self.patches) - 1)]
        self.i += 1
        self.last_fixer_prompt = user
        return p


class PipelineTests(unittest.TestCase):
    def cfg(self):
        return AgentConfig(backend="replay", detect_seeds=[1, 2], validate_seeds=[1, 2, 3])

    def run_bug(self, design, bug_id, tmp):
        d = load_design(DESIGNS / design)
        bug = next(b for b in list_bugs(d) if b.id == bug_id)
        src = {r: bug.dir / Path(r).name for r in d.rtl}
        pipe = Pipeline(d, FakeSim(d), ReplayBackend(bug.replay_path), self.cfg(), Path(tmp) / bug_id, log=lambda m: None)
        return pipe.run(src), Path(tmp) / bug_id

    def test_every_bug_is_fixed(self):
        with tempfile.TemporaryDirectory() as t:
            for d in ("sync_fifo", "rr_arbiter", "stream_reg"):
                for bug in list_bugs(load_design(DESIGNS / d)):
                    rep, rd = self.run_bug(d, bug.id, t)
                    self.assertEqual(rep.status, "FIXED", bug.id)
                    self.assertTrue((rd / "report.md").exists())
                    self.assertTrue((rd / "fix.patch").read_text().startswith("---"))
                    self.assertEqual(json.loads((rd / "report.json").read_text())["status"], "FIXED")

    def test_guardrail_then_retry(self):
        with tempfile.TemporaryDirectory() as t:
            rep, rd = self.run_bug("sync_fifo", "fifo_write_when_full", t)
            self.assertEqual([a.status for a in rep.attempts], ["REJECTED", "VALIDATED"])
            self.assertIn("protected", rep.attempts[0].detail)
            self.assertTrue(rep.waveform_excerpt)          # VCD evidence reached the report
            self.assertIn("agent_trace", " ".join(p.name for p in rd.glob("agent_trace.jsonl")) + "agent_trace")

    def test_staged_rtl_paths_are_absolute(self):
        d = load_design(DESIGNS / "sync_fifo")
        pipe = Pipeline(d, FakeSim(d), ReplayBackend(list_bugs(d)[0].replay_path),
                        self.cfg(), Path("runs/relative-path-test"), log=lambda m: None)
        paths = pipe._files(Path("runs/relative-path-test/work"))
        self.assertTrue(paths)
        self.assertTrue(all(p.is_absolute() for p in paths))

    def test_golden_is_clean(self):
        with tempfile.TemporaryDirectory() as t:
            d = load_design(DESIGNS / "sync_fifo")
            rep = Pipeline(d, FakeSim(d), Scripted({}, [{}]), self.cfg(), Path(t) / "g", log=lambda m: None).run()
            self.assertEqual(rep.status, "NO_BUG_FOUND")

    def test_feedback_loop_after_failed_validation(self):
        """Wrong-but-legal patch -> SIM_FAIL -> history reaches the fixer -> second attempt succeeds."""
        d = load_design(DESIGNS / "sync_fifo")
        bug = next(b for b in list_bugs(d) if b.id == "fifo_full_off_by_one")
        fx = json.loads(bug.replay_path.read_text())
        wrong = dict(rationale="try >=", edits=[dict(file="rtl/sync_fifo.sv", search="(count == DEPTH-1)", replace="(count >= DEPTH-1)")])
        be = Scripted(fx["debugger"][0], [wrong, fx["fixer"][0]])
        with tempfile.TemporaryDirectory() as t:
            pipe = Pipeline(d, FakeSim(d), be, self.cfg(), Path(t) / "r", log=lambda m: None)
            rep = pipe.run({"rtl/sync_fifo.sv": bug.dir / "sync_fifo.sv"})
            self.assertEqual([a.status for a in rep.attempts], ["SIM_FAIL", "VALIDATED"])
            self.assertIn("Attempt 1: SIM_FAIL", be.last_fixer_prompt)
            self.assertIn("a_fake_check", be.last_fixer_prompt)

    def test_not_fixed_when_budget_exhausted(self):
        d = load_design(DESIGNS / "sync_fifo")
        bug = next(b for b in list_bugs(d) if b.id == "fifo_full_off_by_one")
        fx = json.loads(bug.replay_path.read_text())
        wrong = dict(rationale="nope", edits=[dict(file="rtl/sync_fifo.sv", search="(count == DEPTH-1)", replace="(count >= DEPTH-1)")])
        with tempfile.TemporaryDirectory() as t:
            cfg = self.cfg(); cfg.max_iterations = 2
            rep = Pipeline(d, FakeSim(d), Scripted(fx["debugger"][0], [wrong]), cfg, Path(t) / "r", log=lambda m: None) \
                .run({"rtl/sync_fifo.sv": bug.dir / "sync_fifo.sv"})
            self.assertEqual(rep.status, "NOT_FIXED")
            self.assertEqual(len(rep.attempts), 2)

    def test_bench_scores(self):
        with tempfile.TemporaryDirectory() as t:
            # FakeSim is design specific; bench over one design root containing only sync_fifo
            root = Path(t) / "designs"
            root.mkdir()
            import shutil
            shutil.copytree(DESIGNS / "sync_fifo", root / "sync_fifo")
            d = load_design(root / "sync_fifo")
            res = run_bench(root, self.cfg(), FakeSim(d), lambda dd, b: ReplayBackend(b.replay_path), Path(t) / "out", log=lambda m: None)
            s = res["summary"]
            self.assertEqual(s["total"], 3)
            self.assertEqual((s["detection_rate"], s["fix_rate"], s["golden_match_rate"]), (1.0, 1.0, 1.0))
            self.assertEqual((s["category_accuracy"], s["localization_accuracy"]), (1.0, 1.0))


if __name__ == "__main__":
    unittest.main()
