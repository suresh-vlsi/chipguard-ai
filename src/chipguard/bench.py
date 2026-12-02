"""Benchmark harness: run the full agent over every injected bug and score it against ground truth."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Callable

from .agents.verifier import verify
from .backends.base import Backend
from .config import AgentConfig, BugInfo, find_design_dirs, list_bugs, load_design
from .models import DesignSpec
from .pipeline import Pipeline
from .tools.sim import Simulator


def normalize(text: str) -> str:
    return "\n".join(l.rstrip() for l in text.splitlines() if l.strip())


def location_hit(diag_file: str, diag_lines: list[int], bug: BugInfo, slack: int = 2) -> bool:
    if not diag_file or Path(diag_file).name != Path(bug.file).name:
        return False
    lo, hi = (diag_lines + diag_lines)[:2]
    lo, hi = min(lo, hi), max(lo, hi)
    return lo - slack <= bug.lines[1] and hi + slack >= bug.lines[0]


def smoke(designs_root: Path, cfg: AgentConfig, sim: Simulator, workdir: Path, log=print) -> bool:
    """Golden RTL must pass; every injected bug must be caught by the checkers (no LLM involved)."""
    ok = True
    for ddir in find_design_dirs(designs_root):
        d = load_design(ddir)
        rep = verify(d, sim, [d.root / r for r in d.rtl], workdir / d.name / "golden", cfg.detect_seeds)
        log(f"{'PASS' if rep.passed else 'FAIL'}  {d.name}: golden RTL clean on {len(cfg.detect_seeds)} seeds")
        if not rep.passed:
            ok = False
            for e in rep.lint.errors[:3]:
                log(f"      lint error: {e[:160]}")
            for g in rep.signature()[:3]:
                log(f"      unexpected failure {g['name']} @ {g['first_time_ns']}ns: {g['message'][:300]}")
        for bug in list_bugs(d):
            files = [(bug.dir / Path(r).name) if (bug.dir / Path(r).name).exists() else d.root / r for r in d.rtl]
            rep = verify(d, sim, files, workdir / d.name / bug.id, cfg.detect_seeds)
            # A bug is caught only when lint/build succeeded and a functional
            # testbench or assertion actually reported a failure.
            caught = (
                rep.lint.ok
                and bool(rep.results)
                and all(r.compiled for r in rep.results)
                and any(f.kind in ("sva", "tb") for r in rep.results for f in r.failures)
            )
            checks = ", ".join(sorted({g["name"] for g in rep.signature()}))[:90]
            log(f"{'PASS' if caught else 'FAIL'}  {d.name}/{bug.id}: bug {'detected' if caught else 'ESCAPED'}  [{checks}]")
            ok &= caught
    return ok


def run_bench(designs_root: Path, cfg: AgentConfig, sim: Simulator,
              backend_factory: Callable[[DesignSpec, BugInfo], Backend], out_dir: Path, log=print) -> dict:
    rows = []
    t0 = time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for ddir in find_design_dirs(designs_root):
        d = load_design(ddir)
        golden = {r: normalize((d.root / r).read_text()) for r in d.rtl}
        for bug in list_bugs(d):
            sources = {r: bug.dir / Path(r).name for r in d.rtl if (bug.dir / Path(r).name).exists()}
            run_dir = out_dir / f"{stamp}_{d.name}_{bug.id}"
            pipe = Pipeline(d, sim, backend_factory(d, bug), cfg, run_dir, log=lambda m: None)
            rep = pipe.run(sources)
            fixed_rtl = {r: normalize((run_dir / "fixed" / r).read_text())
                         for r in d.rtl if (run_dir / "fixed" / r).exists()}
            dg = rep.diagnosis
            row = dict(
                design=d.name, bug=bug.id, title=bug.title,
                detected=(
                    bool(rep.initial.get("lint", {}).get("ok"))
                    and bool(rep.initial.get("seeds"))
                    and all(seed.get("compiled", False) for seed in rep.initial.get("seeds", []))
                    and any(
                        failure.get("kind") in ("sva", "tb")
                        for seed in rep.initial.get("seeds", [])
                        for failure in seed.get("failures", [])
                    )
                ),
                fixed=rep.status == "FIXED",
                attempts=len(rep.attempts),
                rejected=sum(1 for a in rep.attempts if a.status == "REJECTED"),
                exact_golden=bool(fixed_rtl) and fixed_rtl == golden,
                category_ok=bool(dg) and dg.root_cause_category == bug.category,
                location_ok=bool(dg) and location_hit(dg.suspect_file, dg.suspect_lines, bug),
                first_check=(rep.initial.get("signature") or [{}])[0].get("name", ""),
                seconds=round(rep.elapsed_s, 1), run_dir=str(run_dir))
            rows.append(row)
            log(f"{d.name:11s} {bug.id:24s} detected={row['detected']!s:5} fixed={row['fixed']!s:5} "
                f"attempts={row['attempts']} golden_match={row['exact_golden']!s:5} "
                f"cat={row['category_ok']!s:5} loc={row['location_ok']!s:5} ({row['seconds']}s)")
    n = max(len(rows), 1)
    summary = dict(
        total=len(rows),
        detection_rate=sum(r["detected"] for r in rows) / n,
        fix_rate=sum(r["fixed"] for r in rows) / n,
        golden_match_rate=sum(r["exact_golden"] for r in rows) / n,
        category_accuracy=sum(r["category_ok"] for r in rows) / n,
        localization_accuracy=sum(r["location_ok"] for r in rows) / n,
        mean_attempts=sum(r["attempts"] for r in rows) / n,
        elapsed_s=round(time.time() - t0, 1))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"bench_{stamp}.json").write_text(json.dumps(dict(summary=summary, rows=rows), indent=2))
    (out_dir / f"bench_{stamp}.md").write_text(bench_markdown(summary, rows, cfg))
    return dict(summary=summary, rows=rows, stamp=stamp)


def bench_markdown(summary: dict, rows: list[dict], cfg: AgentConfig) -> str:
    L = ["# CHIPGUARD AI benchmark", "", f"Backend: `{cfg.backend}` | model: `{cfg.model}` | max attempts: {cfg.max_iterations}", "",
         "| design | bug | detected | fixed | attempts | = golden | category | location | first failing check |",
         "|---|---|---|---|---|---|---|---|---|"]
    mark = lambda b: "yes" if b else "no"
    for r in rows:
        L.append(f"| {r['design']} | `{r['bug']}` | {mark(r['detected'])} | {mark(r['fixed'])} | {r['attempts']} | "
                 f"{mark(r['exact_golden'])} | {mark(r['category_ok'])} | {mark(r['location_ok'])} | `{r['first_check']}` |")
    s = summary
    L += ["", f"**{s['total']} bugs** - detection {s['detection_rate']:.0%}, validated fix {s['fix_rate']:.0%}, "
              f"identical to golden RTL {s['golden_match_rate']:.0%}, category {s['category_accuracy']:.0%}, "
              f"localisation {s['localization_accuracy']:.0%}, mean attempts {s['mean_attempts']:.2f}.", ""]
    return "\n".join(L)
