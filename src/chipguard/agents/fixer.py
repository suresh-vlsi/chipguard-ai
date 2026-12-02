"""Fixer agent: diagnosis -> minimal search/replace patch (tool-using LLM)."""
from __future__ import annotations

from pathlib import Path

from ..backends.base import Backend
from ..models import Attempt, DesignSpec, Diagnosis, Patch
from . import prompts
from .debugger import read_blocks
from .toolbox import PATCH_TOOL, ToolBox


def diagnosis_markdown(d: Diagnosis) -> str:
    ev = "\n".join(f"  - {e}" for e in d.evidence)
    return (f"- category: {d.root_cause_category}\n- summary: {d.summary}\n- explanation: {d.explanation}\n"
            f"- suspect: {d.suspect_file} lines {d.suspect_lines}\n- confidence: {d.confidence}\n- evidence:\n{ev}")


def history_markdown(attempts: list[Attempt]) -> str:
    out = []
    for a in attempts:
        sig = "; ".join(f"{g['name']}@{g['first_time_ns']}ns" for g in a.signature[:6]) or "n/a"
        out.append(f"### Attempt {a.index}: {a.status}\nRationale: {a.patch.rationale}\n"
                   f"Why it failed: {a.detail}\nRemaining failures: {sig}\n```diff\n{a.diff or '(no diff - patch rejected)'}\n```")
    return "\n".join(out)


class FixerAgent:
    def __init__(self, backend: Backend) -> None:
        self.backend = backend

    def propose(self, design: DesignSpec, rtl_dir: Path, diagnosis: Diagnosis, history: list[Attempt]) -> Patch:
        tb = ToolBox(design, rtl_dir)
        user = prompts.fixer_user(design.name, design.spec_text(), diagnosis_markdown(diagnosis),
                                  read_blocks(design, rtl_dir, design.rtl), history_markdown(history))
        raw = self.backend.run("fixer", prompts.FIXER_SYSTEM, user,
                               tb.schemas(PATCH_TOOL, ["read_file", "grep"]), tb.handlers(), "submit_patch")
        return Patch.from_dict(raw)
