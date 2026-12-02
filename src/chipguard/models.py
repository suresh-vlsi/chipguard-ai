"""Plain dataclasses shared by all stages. Everything is JSON-serialisable via ``to_dict``."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional

ROOT_CAUSE_CATEGORIES = [
    "flag_logic", "counter_logic", "handshake_protocol", "arbitration_logic",
    "reset_value", "data_path", "other",
]


@dataclass
class DesignSpec:
    name: str
    root: Path
    top: str
    tb_top: str
    clk_period_ns: int
    rtl: list[str]
    tb: list[str]
    sva: list[str]
    spec_file: Optional[str] = None

    def spec_text(self) -> str:
        if self.spec_file and (self.root / self.spec_file).exists():
            return (self.root / self.spec_file).read_text()
        return "(no specification provided)"

    @property
    def protected(self) -> list[str]:
        """Files the agent must never modify (testbench + assertions)."""
        return list(self.tb) + list(self.sva)


@dataclass
class Failure:
    kind: str                 # sva | tb | timeout | compile
    name: str                 # assertion name / tb failure kind / "compile"
    time_ns: Optional[int]
    message: str
    raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BuildResult:
    ok: bool
    log: str
    exe: Optional[Path] = None
    failures: list[Failure] = field(default_factory=list)
    workdir: Optional[Path] = None


@dataclass
class LintResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    log: str = ""


@dataclass
class SimResult:
    seed: int
    compiled: bool
    passed: bool
    failures: list[Failure] = field(default_factory=list)
    log: str = ""
    vcd_path: Optional[Path] = None
    duration_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return dict(seed=self.seed, compiled=self.compiled, passed=self.passed,
                    failures=[f.to_dict() for f in self.failures],
                    vcd=str(self.vcd_path) if self.vcd_path else None,
                    duration_s=round(self.duration_s, 3))


@dataclass
class VerifyReport:
    lint: LintResult
    results: list[SimResult]

    @property
    def passed(self) -> bool:
        return self.lint.ok and all(r.passed for r in self.results) and bool(self.results)

    @property
    def failing(self) -> list[SimResult]:
        return [r for r in self.results if not r.passed]

    def signature(self) -> list[dict[str, Any]]:
        """Unique (kind,name) failure groups with first time and total count, earliest first."""
        groups: dict[tuple[str, str], dict[str, Any]] = {}
        for r in self.results:
            for f in r.failures:
                g = groups.setdefault((f.kind, f.name), dict(
                    kind=f.kind, name=f.name, first_time_ns=f.time_ns, count=0,
                    message=f.message, seed=r.seed))
                g["count"] += 1
                if f.time_ns is not None and (g["first_time_ns"] is None or f.time_ns < g["first_time_ns"]):
                    g.update(first_time_ns=f.time_ns, message=f.message, seed=r.seed)
        return sorted(groups.values(), key=lambda g: (g["first_time_ns"] is None, g["first_time_ns"] or 0))

    def primary_failure(self) -> Optional[tuple[SimResult, Failure]]:
        best: Optional[tuple[SimResult, Failure]] = None
        for r in self.failing:
            for f in r.failures:
                key = (f.time_ns is None, f.time_ns or 0)
                if best is None or key < (best[1].time_ns is None, best[1].time_ns or 0):
                    best = (r, f)
        return best

    def to_dict(self) -> dict[str, Any]:
        return dict(passed=self.passed,
                    lint=dict(ok=self.lint.ok, errors=self.lint.errors, warnings=self.lint.warnings[:20]),
                    seeds=[r.to_dict() for r in self.results], signature=self.signature())


@dataclass
class Diagnosis:
    root_cause_category: str
    summary: str
    explanation: str
    suspect_file: str
    suspect_lines: list[int]
    confidence: float
    evidence: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Diagnosis":
        lines = [int(x) for x in d.get("suspect_lines", [])][:2] or [0, 0]
        return cls(
            root_cause_category=str(d.get("root_cause_category", "other")),
            summary=str(d.get("summary", "")), explanation=str(d.get("explanation", "")),
            suspect_file=str(d.get("suspect_file", "")), suspect_lines=lines,
            confidence=float(d.get("confidence", 0.0)), evidence=[str(e) for e in d.get("evidence", [])])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Edit:
    file: str
    search: str
    replace: str


@dataclass
class Patch:
    rationale: str
    edits: list[Edit]

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Patch":
        return cls(rationale=str(d.get("rationale", "")),
                   edits=[Edit(str(e["file"]), str(e["search"]), str(e["replace"])) for e in d.get("edits", [])])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Attempt:
    index: int
    patch: Patch
    status: str                       # REJECTED | LINT_FAIL | COMPILE_FAIL | SIM_FAIL | VALIDATED
    detail: str = ""
    diff: str = ""
    lint_warnings: int = 0
    sim: list[dict[str, Any]] = field(default_factory=list)
    signature: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunReport:
    design: str
    status: str                       # FIXED | NOT_FIXED | NO_BUG_FOUND | BUILD_BROKEN
    run_dir: str
    initial: dict[str, Any] = field(default_factory=dict)
    waveform_excerpt: str = ""
    diagnosis: Optional[Diagnosis] = None
    attempts: list[Attempt] = field(default_factory=list)
    final_diff: str = ""
    backend: str = ""
    elapsed_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return dict(design=self.design, status=self.status, run_dir=self.run_dir, backend=self.backend,
                    elapsed_s=round(self.elapsed_s, 2), initial=self.initial,
                    waveform_excerpt=self.waveform_excerpt,
                    diagnosis=self.diagnosis.to_dict() if self.diagnosis else None,
                    attempts=[a.to_dict() for a in self.attempts], final_diff=self.final_diff)
