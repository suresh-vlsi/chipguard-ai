"""Simulator abstraction. Verilator is the reference backend (supports SystemVerilog concurrent assertions
and --timing testbenches). Add other simulators by subclassing ``Simulator``."""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from pathlib import Path

from ..models import BuildResult, DesignSpec, Failure, LintResult, SimResult
from .log_parser import parse_lint, parse_sim_log


class Simulator(ABC):
    name = "abstract"

    @abstractmethod
    def lint(self, design: DesignSpec, rtl_files: list[Path], workdir: Path) -> LintResult: ...

    @abstractmethod
    def build(self, design: DesignSpec, rtl_files: list[Path], workdir: Path) -> BuildResult: ...

    @abstractmethod
    def run(self, build: BuildResult, design: DesignSpec, seed: int, workdir: Path) -> SimResult: ...


def _sh(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        return 124, ((e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")) + "\nTIMEOUT"
    except FileNotFoundError as e:
        return 127, f"command not found: {e}"


class VerilatorSimulator(Simulator):
    name = "verilator"

    def __init__(self, binary: str = "verilator", timeout_s: int = 300) -> None:
        self.binary = binary
        self.timeout_s = timeout_s

    @staticmethod
    def available(binary: str = "verilator") -> bool:
        return shutil.which(binary) is not None

    def version(self) -> str:
        rc, out = _sh([self.binary, "--version"], Path("."), 20)
        return out.strip() if rc == 0 else "unavailable"

    def _tb_files(self, d: DesignSpec) -> list[Path]:
        return [d.root / p for p in d.sva + d.tb]

    def lint(self, design: DesignSpec, rtl_files: list[Path], workdir: Path) -> LintResult:
        workdir.mkdir(parents=True, exist_ok=True)
        cmd = [self.binary, "--lint-only", "-Wall", "-Wno-fatal", "-Wno-DECLFILENAME", "-Wno-UNUSEDSIGNAL",
               "-Wno-UNUSEDPARAM", "--top-module", design.top, *map(str, rtl_files)]
        rc, out = _sh(cmd, workdir, self.timeout_s)
        errors, warnings = parse_lint(out)
        return LintResult(ok=(rc == 0 and not errors), errors=errors, warnings=warnings, log=out)

    def build(self, design: DesignSpec, rtl_files: list[Path], workdir: Path) -> BuildResult:
        # Verilator resolves a relative -Mdir from its subprocess cwd. Since we
        # also run Verilator with cwd=workdir, keep -Mdir absolute to avoid
        # accidentally nesting the full runs/... path underneath workdir.
        workdir = workdir.resolve()
        workdir.mkdir(parents=True, exist_ok=True)
        obj = workdir / "obj"
        cmd = [self.binary, "--binary", "--timing", "--assert", "--trace", "-Wno-fatal", "-Wno-lint",
               "-Wno-style", "-Wno-WIDTH", "-Wno-TIMESCALEMOD", "--top-module", design.tb_top,
               "-Mdir", str(obj), "-o", "simv", "-j", "0",
               *map(str, self._tb_files(design)), *map(str, rtl_files)]
        rc, out = _sh(cmd, workdir, self.timeout_s)
        exe = obj / "simv"
        if rc != 0 or not exe.exists():
            fails, _ = parse_sim_log(out)
            fails = [f for f in fails if f.kind == "compile"] or [Failure("compile", "compile_error", None, out[-1500:])]
            return BuildResult(False, out, None, fails, workdir)
        return BuildResult(True, out, exe, [], workdir)

    def run(self, build: BuildResult, design: DesignSpec, seed: int, workdir: Path) -> SimResult:
        sdir = workdir / f"seed{seed}"
        sdir.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        assert build.exe is not None
        rc, out = _sh([str(build.exe), f"+seed={seed}", "+verilator+error+limit+1000"], sdir, self.timeout_s)
        fails, saw_pass = parse_sim_log(out)
        if rc == 124:
            fails.append(Failure("timeout", "timeout", None, "simulation exceeded wall-clock timeout"))
        elif rc != 0 and not fails:
            fails.append(Failure("tb", "nonzero_exit", None, f"simulator exited with code {rc}: {out[-300:]}"))
        passed = rc == 0 and saw_pass and not fails
        if not saw_pass and not fails:
            fails.append(Failure("tb", "no_pass_marker", None, "run ended without [TB_PASS]"))
        vcd = sdir / "wave.vcd"
        return SimResult(seed, True, passed, fails, out, vcd if vcd.exists() else None, time.time() - t0)
