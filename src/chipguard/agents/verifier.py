"""Verifier agent: lint + build + multi-seed simulation, returning a structured VerifyReport."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..models import DesignSpec, Failure, SimResult, VerifyReport
from ..tools.sim import Simulator


def verify(design: DesignSpec, sim: Simulator, rtl_files: list[Path], workdir: Path,
           seeds: list[int], workers: int = 4) -> VerifyReport:
    lint = sim.lint(design, rtl_files, workdir / "lint")
    build = sim.build(design, rtl_files, workdir)
    if not build.ok:
        fails = build.failures or [Failure("compile", "compile_error", None, build.log[-800:])]
        return VerifyReport(lint, [SimResult(seeds[0], False, False, fails, build.log)])
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        results = list(ex.map(lambda s: sim.run(build, design, s, workdir), seeds))
    return VerifyReport(lint, results)


def signature_markdown(report: VerifyReport) -> str:
    sig = report.signature()
    if not sig:
        return "(none)"
    rows = ["| kind | check | first t (ns) | count | seed | message |", "|---|---|---|---|---|---|"]
    for g in sig:
        rows.append(f"| {g['kind']} | `{g['name']}` | {g['first_time_ns']} | {g['count']} | {g['seed']} | {g['message'][:140]} |")
    return "\n".join(rows)
