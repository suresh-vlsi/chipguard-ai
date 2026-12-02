"""Orchestrator: verify -> diagnose -> fix -> validate, looping on validation feedback."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Callable, Optional

from .agents.debugger import DebuggerAgent, build_waveform_excerpt
from .agents.fixer import FixerAgent
from .agents.verifier import signature_markdown, verify
from .backends.base import Backend, BackendError
from .config import AgentConfig
from .models import Attempt, DesignSpec, Patch, RunReport, VerifyReport
from .report import write_reports
from .tools.patcher import apply_patch
from .tools.sim import Simulator


def _log(msg: str) -> None:
    print(f"[chipguard] {msg}", file=sys.stderr, flush=True)


class Pipeline:
    def __init__(self, design: DesignSpec, sim: Simulator, backend: Backend, cfg: AgentConfig,
                 run_dir: Path, log: Callable[[str], None] = _log) -> None:
        self.d, self.sim, self.backend, self.cfg, self.run_dir, self.log = design, sim, backend, cfg, run_dir, log
        self.debugger, self.fixer = DebuggerAgent(backend), FixerAgent(backend)

    # -- helpers --------------------------------------------------------
    def _stage_rtl(self, sources: dict[str, Path], dest: Path) -> dict[str, str]:
        texts: dict[str, str] = {}
        for rel in self.d.rtl:
            src = sources.get(rel, self.d.root / rel)
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest / rel)
            texts[rel] = (dest / rel).read_text()
        return texts

    def _files(self, root: Path) -> list[Path]:
        # Staged RTL may live under a relative runs/... path. Verilator runs
        # with cwd set to its lint/build directory, so passing that relative
        # path makes it resolve against the wrong directory. Always hand the
        # simulator absolute source paths.
        return [(root / rel).resolve() for rel in self.d.rtl]

    def _sim(self, root: Path, workdir: Path, seeds: list[int]) -> VerifyReport:
        return verify(self.d, self.sim, self._files(root), workdir, seeds)

    # -- main -----------------------------------------------------------
    def run(self, sources: Optional[dict[str, Path]] = None) -> RunReport:
        t0 = time.time()
        sources = sources or {}
        self.run_dir.mkdir(parents=True, exist_ok=True)
        rep = RunReport(design=self.d.name, status="NOT_FIXED", run_dir=str(self.run_dir), backend=self.backend.name)

        work = self.run_dir / "work"
        current = self._stage_rtl(sources, work)

        # 1. verify -------------------------------------------------------
        self.log(f"verify {self.d.name}: {len(self.cfg.detect_seeds)} seeds on {self.sim.name}")
        initial = self._sim(work, self.run_dir / "initial", self.cfg.detect_seeds)
        rep.initial = initial.to_dict()
        if initial.passed:
            rep.status = "NO_BUG_FOUND"
            return self._finish(rep, t0)
        if not any(r.compiled for r in initial.results) or not initial.lint.ok:
            rep.status = "BUILD_BROKEN"
            self.log("design does not lint/compile - reporting only")
            return self._finish(rep, t0)
        self.log("FAIL: " + ", ".join(f"{g['name']}@{g['first_time_ns']}ns" for g in initial.signature()[:5]))

        # 2. diagnose -----------------------------------------------------
        rep.waveform_excerpt = build_waveform_excerpt(self.d, initial, self.cfg.waveform_cycles_before)
        self.log("debugger agent: diagnosing")
        try:
            rep.diagnosis = self.debugger.diagnose(self.d, work, initial, rep.waveform_excerpt)
        except BackendError as e:
            self.log(f"debugger failed: {e}")
            return self._finish(rep, t0)
        self.log(f"diagnosis [{rep.diagnosis.root_cause_category}] {rep.diagnosis.summary}")

        # 3. fix + validate loop -----------------------------------------
        for i in range(1, self.cfg.max_iterations + 1):
            self.log(f"fixer agent: attempt {i}/{self.cfg.max_iterations}")
            try:
                patch = self.fixer.propose(self.d, work, rep.diagnosis, rep.attempts)
            except BackendError as e:
                self.log(f"fixer failed: {e}")
                break
            attempt = self._try_patch(i, patch, current)
            rep.attempts.append(attempt)
            self.log(f"attempt {i}: {attempt.status} {attempt.detail[:120]}")
            if attempt.status == "VALIDATED":
                rep.status = "FIXED"
                rep.final_diff = attempt.diff
                fixed = self.run_dir / "fixed"
                shutil.copytree(self.run_dir / f"attempt_{i}" / "rtl", fixed / "rtl", dirs_exist_ok=True)
                (self.run_dir / "fix.patch").write_text(attempt.diff)
                break
        return self._finish(rep, t0)

    def _try_patch(self, i: int, patch: Patch, current: dict[str, str]) -> Attempt:
        out = apply_patch(patch, self.d, current, self.cfg.max_patch_lines)
        if not out.ok:
            return Attempt(i, patch, "REJECTED", out.reason)
        adir = self.run_dir / f"attempt_{i}"
        for rel, txt in out.new_files.items():
            (adir / rel).parent.mkdir(parents=True, exist_ok=True)
            (adir / rel).write_text(txt)
        v = self._sim(adir, adir / "sim", self.cfg.validate_seeds)
        a = Attempt(i, patch, "", diff=out.diff, lint_warnings=len(v.lint.warnings),
                    sim=[r.to_dict() for r in v.results], signature=v.signature())
        if not v.lint.ok:
            a.status, a.detail = "LINT_FAIL", "; ".join(v.lint.errors[:3])
        elif not any(r.compiled for r in v.results):
            a.status, a.detail = "COMPILE_FAIL", v.results[0].failures[0].message[:300]
        elif not v.passed:
            bad = [r.seed for r in v.failing]
            a.status = "SIM_FAIL"
            a.detail = f"{len(bad)}/{len(v.results)} seeds failing ({bad}); " + signature_markdown(v).splitlines()[-1]
        else:
            a.status, a.detail = "VALIDATED", f"lint clean, {len(v.results)}/{len(v.results)} seeds pass, 0 assertion failures"
        return a

    def _finish(self, rep: RunReport, t0: float) -> RunReport:
        rep.elapsed_s = time.time() - t0
        if self.backend.trace:
            (self.run_dir / "agent_trace.jsonl").write_text(
                "\n".join(json.dumps(e, default=str) for e in self.backend.trace) + "\n")
        write_reports(rep, self.run_dir)
        return rep
