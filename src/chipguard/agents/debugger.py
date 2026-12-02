"""Debugger agent: evidence -> root-cause diagnosis (tool-using LLM)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..backends.base import Backend
from ..models import DesignSpec, Diagnosis, VerifyReport
from ..tools.vcd import VCD, excerpt
from . import prompts
from .toolbox import DIAGNOSIS_TOOL, ToolBox, numbered
from .verifier import signature_markdown


def build_waveform_excerpt(design: DesignSpec, report: VerifyReport, cycles_before: int) -> str:
    prim = report.primary_failure()
    if not prim:
        return ""
    res, fail = prim
    if not res.vcd_path or fail.time_ns is None or not Path(res.vcd_path).exists():
        return ""
    try:
        return excerpt(VCD.parse(res.vcd_path), fail.time_ns, design.clk_period_ns, design.tb_top,
                       cycles_before=cycles_before)
    except Exception as e:                                           # waveform is best-effort evidence
        return f"(waveform parsing failed: {e})"


def read_blocks(design: DesignSpec, root: Path, rels: list[str], numbered_lines: bool = True) -> str:
    out = []
    for rel in rels:
        txt = (root / rel).read_text()
        out.append(f"### {rel}\n```systemverilog\n{numbered(txt) if numbered_lines else txt}\n```")
    return "\n".join(out)


class DebuggerAgent:
    def __init__(self, backend: Backend) -> None:
        self.backend = backend

    def diagnose(self, design: DesignSpec, rtl_dir: Path, report: VerifyReport, waveform: str) -> Diagnosis:
        prim = report.primary_failure()
        vcd = prim[0].vcd_path if prim else None
        tfail = prim[1].time_ns if prim else None
        tb = ToolBox(design, rtl_dir, vcd, tfail)
        if prim:
            r, f = prim
            primary_md = (f"- kind: {f.kind}\n- check: `{f.name}`\n- time: {f.time_ns} ns (seed {r.seed})\n"
                          f"- message: {f.message}\n- raw: `{f.raw}`")
        else:
            primary_md = "(no failure recorded)"
        user = prompts.debugger_user(
            design.name, design.spec_text(), signature_markdown(report), primary_md,
            waveform or "(not available)", read_blocks(design, rtl_dir, design.rtl),
            read_blocks(design, design.root, design.sva, numbered_lines=False))
        raw = self.backend.run("debugger", prompts.DEBUGGER_SYSTEM, user,
                               tb.schemas(DIAGNOSIS_TOOL), tb.handlers(), "submit_diagnosis")
        return Diagnosis.from_dict(raw)
