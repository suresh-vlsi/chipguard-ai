"""chipguard command line interface."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Optional

from . import __version__
from .backends.base import Backend, BackendError
from .backends.ollama_backend import OllamaBackend
from .backends.replay_backend import ReplayBackend
from .backends.sarvam_backend import SarvamBackend
from .bench import run_bench, smoke
from .config import AgentConfig, BugInfo, find_design_dirs, list_bugs, load_agent_config, load_design
from .models import DesignSpec
from .pipeline import Pipeline
from .agents.verifier import signature_markdown, verify
from .tools.sim import VerilatorSimulator
from .tools.remote_sim import RemoteDockerSimulator


def _sources(design: DesignSpec, bug_id: Optional[str], rtl: Optional[str]) -> tuple[dict[str, Path], Optional[BugInfo]]:
    if bug_id and rtl:
        raise SystemExit("use either --bug or --rtl")
    if bug_id:
        bug = next((b for b in list_bugs(design) if b.id == bug_id), None)
        if not bug:
            raise SystemExit(f"unknown bug '{bug_id}'. available: {[b.id for b in list_bugs(design)]}")
        return {r: bug.dir / Path(r).name for r in design.rtl if (bug.dir / Path(r).name).exists()}, bug
    if rtl:
        p = Path(rtl).resolve()
        match = next((r for r in design.rtl if Path(r).name == p.name), None)
        if not match:
            raise SystemExit(f"{p.name} does not match any RTL file of the design: {design.rtl}")
        return {match: p}, None
    return {}, None


def _backend(cfg: AgentConfig, bug: Optional[BugInfo]) -> Backend:
    if cfg.backend == "replay":
        if not bug:
            raise SystemExit("--backend replay needs --bug (recorded answers exist only for catalogued bugs)")
        return ReplayBackend(bug.replay_path)
    if cfg.backend == "ollama":
        return OllamaBackend(
            model=cfg.model,
            max_steps=cfg.max_tool_steps,
            host=os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"),
        )
    if cfg.backend == "sarvam":
        return SarvamBackend(
            model=os.environ.get("SARVAM_MODEL", "glm5.3"),
            max_steps=cfg.max_tool_steps,
            api_key=os.environ.get("SARVAM_API_KEY"),
            base_url=os.environ.get("SARVAM_BASE_URL", "https://api.sarvam.ai/v2"),
        )
    raise SystemExit(f"unsupported backend: {cfg.backend}. Choose ollama, sarvam or replay.")


def _cfg(args: argparse.Namespace) -> AgentConfig:
    cfg = load_agent_config(getattr(args, "config", None))
    if getattr(args, "backend", None):
        cfg.backend = args.backend
    if getattr(args, "model", None):
        cfg.model = args.model
    if getattr(args, "max_iterations", None):
        cfg.max_iterations = args.max_iterations
    return cfg


def cmd_doctor(args: argparse.Namespace) -> int:
    ok = True
    v = VerilatorSimulator()
    print(f"chipguard {__version__}  python {sys.version.split()[0]}")
    if v.available():
        print(f"verilator : {v.version()}")
    else:
        print("verilator : NOT FOUND (use the Docker image: `make docker-build`)")
        ok = False
    print(f"make/g++  : {'ok' if shutil.which('make') and shutil.which('g++') else 'MISSING (needed by verilator --binary)'}")
    print(f"ollama    : {'available' if shutil.which('ollama') else 'not installed (optional for local AI)'}")
    print("AI cost   : $0 required (local Ollama or deterministic replay)")
    return 0 if ok else 1


def cmd_list(args: argparse.Namespace) -> int:
    for ddir in find_design_dirs(args.designs):
        d = load_design(ddir)
        print(f"{d.name}  (top={d.top})")
        for b in list_bugs(d):
            print(f"   - {b.id:26s} [{b.category}] {b.title}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = load_design(args.design)
    sources, _ = _sources(d, args.bug, args.rtl)
    files = [sources.get(r, d.root / r) for r in d.rtl]
    sim = VerilatorSimulator(timeout_s=cfg.sim_timeout_s)
    rep = verify(d, sim, files, Path(cfg.runs_dir) / f"verify_{d.name}_{int(time.time())}", cfg.detect_seeds)
    print(f"lint: {'ok' if rep.lint.ok else 'ERRORS'} ({len(rep.lint.warnings)} warnings)")
    for r in rep.results:
        print(f"seed {r.seed}: {'PASS' if r.passed else 'FAIL'} ({len(r.failures)} failures, {r.duration_s:.1f}s)")
    if not rep.passed:
        print("\n" + signature_markdown(rep))
    return 0 if rep.passed else 1


def cmd_fix(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = load_design(args.design)
    sources, bug = _sources(d, args.bug, args.rtl)
    backend = _backend(cfg, bug)
    sim = RemoteDockerSimulator(timeout_s=cfg.sim_timeout_s) if os.environ.get("CHIPGUARD_SIMULATOR") == "remote" else VerilatorSimulator(timeout_s=cfg.sim_timeout_s)
    run_dir = Path(cfg.runs_dir) / f"{time.strftime('%Y%m%d-%H%M%S')}_{d.name}_{args.bug or 'custom'}"
    rep = Pipeline(d, sim, backend, cfg, run_dir).run(sources)
    print(f"\nstatus: {rep.status}\nreport: {run_dir / 'report.md'}")
    if rep.status == "FIXED":
        print(f"patch : {run_dir / 'fix.patch'}\nfixed : {run_dir / 'fixed'}")
    return 0 if rep.status in ("FIXED", "NO_BUG_FOUND") else 2


def cmd_bench(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    sim = VerilatorSimulator(timeout_s=cfg.sim_timeout_s)

    def factory(d: DesignSpec, bug: BugInfo) -> Backend:
        return _backend(cfg, bug)

    res = run_bench(Path(args.designs), cfg, sim, factory, Path(cfg.runs_dir) / "bench",
                    log=lambda m: print(m, flush=True))
    s = res["summary"]
    print(f"\n{s['total']} bugs | detect {s['detection_rate']:.0%} | fixed {s['fix_rate']:.0%} | "
          f"golden-match {s['golden_match_rate']:.0%} | category {s['category_accuracy']:.0%} | "
          f"location {s['localization_accuracy']:.0%}")
    return 0 if s["fix_rate"] == 1.0 else 2


def cmd_smoke(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    sim = VerilatorSimulator(timeout_s=cfg.sim_timeout_s)
    ok = smoke(Path(args.designs), cfg, sim, Path(cfg.runs_dir) / "smoke")
    print("\nSMOKE " + ("PASSED" if ok else "FAILED"))
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="chipguard", description="CHIPGUARD AI: RTL verification, debugging and repair")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--config", help="path to agent.toml (default: config/agent.toml)")
        sp.add_argument("--backend", choices=["ollama", "sarvam", "replay"])
        sp.add_argument("--model")

    s = sub.add_parser("doctor", help="check the toolchain"); s.set_defaults(fn=cmd_doctor)
    s = sub.add_parser("list", help="list designs and catalogued bugs"); s.add_argument("--designs", default="designs"); s.set_defaults(fn=cmd_list)

    s = sub.add_parser("verify", help="lint + simulate a design (no AI)"); common(s)
    s.add_argument("design"); s.add_argument("--bug"); s.add_argument("--rtl"); s.set_defaults(fn=cmd_verify)

    s = sub.add_parser("fix", help="verify -> diagnose -> fix -> validate"); common(s)
    s.add_argument("design"); s.add_argument("--bug"); s.add_argument("--rtl")
    s.add_argument("--max-iterations", type=int); s.set_defaults(fn=cmd_fix)

    s = sub.add_parser("bench", help="run the agent on every catalogued bug and score it"); common(s)
    s.add_argument("--designs", default="designs"); s.add_argument("--max-iterations", type=int); s.set_defaults(fn=cmd_bench)

    s = sub.add_parser("smoke", help="golden RTL passes and every bug is caught (no AI)"); common(s)
    s.add_argument("--designs", default="designs"); s.set_defaults(fn=cmd_smoke)
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except BackendError as e:
        print(f"backend error: {e}", file=sys.stderr)
        return 3
