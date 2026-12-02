"""Read-only investigation tools exposed to the LLM agents (sandboxed to the design + workspace)."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Optional

from ..models import DesignSpec
from ..tools.vcd import VCD, excerpt

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "list_files": {
        "name": "list_files", "description": "List the RTL (editable), testbench, assertion and spec files.",
        "input_schema": {"type": "object", "properties": {}}},
    "read_file": {
        "name": "read_file", "description": "Read a file with line numbers. Path is relative to the design root, e.g. 'rtl/foo.sv'.",
        "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    "grep": {
        "name": "grep", "description": "Regex search across all design files; returns file:line:text (max 60 hits).",
        "input_schema": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}},
    "get_waveform": {
        "name": "get_waveform",
        "description": ("Cycle table of signals sampled just before each rising edge around a time in the failing run. "
                        "Use to inspect internal state before the failure."),
        "input_schema": {"type": "object", "properties": {
            "center_time_ns": {"type": "integer", "description": "time of interest (defaults to first failure)"},
            "cycles_before": {"type": "integer"},
            "signals": {"type": "array", "items": {"type": "string"},
                        "description": "optional glob patterns on hierarchical names, e.g. ['*count*']"}}}},
}

DIAGNOSIS_TOOL = {
    "name": "submit_diagnosis",
    "description": "Submit the final root-cause diagnosis. Call exactly once when done investigating.",
    "input_schema": {"type": "object", "properties": {
        "root_cause_category": {"type": "string", "enum": [
            "flag_logic", "counter_logic", "handshake_protocol", "arbitration_logic", "reset_value", "data_path", "other"]},
        "summary": {"type": "string", "description": "one sentence"},
        "explanation": {"type": "string", "description": "why the RTL violates the spec and how it produces the observed failures"},
        "suspect_file": {"type": "string"},
        "suspect_lines": {"type": "array", "items": {"type": "integer"}, "description": "[first_line, last_line]"},
        "confidence": {"type": "number", "description": "0..1"},
        "evidence": {"type": "array", "items": {"type": "string"}}},
        "required": ["root_cause_category", "summary", "explanation", "suspect_file", "suspect_lines", "confidence", "evidence"]},
}

PATCH_TOOL = {
    "name": "submit_patch",
    "description": "Submit the fix as exact search/replace edits on RTL files. Call exactly once.",
    "input_schema": {"type": "object", "properties": {
        "rationale": {"type": "string"},
        "edits": {"type": "array", "items": {"type": "object", "properties": {
            "file": {"type": "string", "description": "rtl path relative to design root"},
            "search": {"type": "string", "description": "exact existing text; must occur exactly once"},
            "replace": {"type": "string"}}, "required": ["file", "search", "replace"]}}},
        "required": ["rationale", "edits"]},
}


def numbered(text: str) -> str:
    return "\n".join(f"{i:4d}  {l}" for i, l in enumerate(text.split("\n"), 1))


class ToolBox:
    def __init__(self, design: DesignSpec, rtl_dir: Path, vcd_path: Optional[Path] = None,
                 first_fail_ns: Optional[int] = None) -> None:
        self.d, self.rtl_dir = design, rtl_dir
        self.vcd_path, self.first_fail_ns = vcd_path, first_fail_ns
        self._vcd: Optional[VCD] = None

    # -- path handling -------------------------------------------------
    def resolve(self, rel: str) -> Path:
        rel = Path(rel).as_posix().lstrip("./")
        if ".." in Path(rel).parts:
            raise ValueError("path escapes the design directory")
        if rel in {Path(p).as_posix() for p in self.d.rtl}:
            return self.rtl_dir / rel            # workspace copy (current RTL under test)
        p = (self.d.root / rel).resolve()
        if self.d.root.resolve() not in p.parents and p != self.d.root.resolve():
            raise ValueError("path escapes the design directory")
        if "bugs" in Path(rel).parts:
            raise ValueError("bug catalog is not visible to agents")
        if not p.exists():
            raise FileNotFoundError(rel)
        return p

    def all_files(self) -> list[str]:
        return list(self.d.rtl) + list(self.d.tb) + list(self.d.sva) + ([self.d.spec_file] if self.d.spec_file else [])

    # -- tools ---------------------------------------------------------
    def list_files(self, _: dict[str, Any]) -> str:
        return json.dumps(dict(editable_rtl=self.d.rtl, testbench=self.d.tb, assertions=self.d.sva, spec=self.d.spec_file))

    def read_file(self, a: dict[str, Any]) -> str:
        return numbered(self.resolve(a["path"]).read_text())

    def grep(self, a: dict[str, Any]) -> str:
        rx = re.compile(a["pattern"])
        hits = []
        for rel in self.all_files():
            for i, line in enumerate(self.resolve(rel).read_text().split("\n"), 1):
                if rx.search(line):
                    hits.append(f"{rel}:{i}:{line.strip()}")
        return "\n".join(hits[:60]) or "no matches"

    def get_waveform(self, a: dict[str, Any]) -> str:
        if not self.vcd_path or not Path(self.vcd_path).exists():
            return "no waveform available for this run"
        if self._vcd is None:
            self._vcd = VCD.parse(self.vcd_path)
        t = a.get("center_time_ns", self.first_fail_ns)
        if t is None:
            return "no failure time known; pass center_time_ns"
        return excerpt(self._vcd, float(t), self.d.clk_period_ns, self.d.tb_top,
                       cycles_before=int(a.get("cycles_before", 8)), include=a.get("signals"))

    def handlers(self) -> dict[str, Callable[[dict[str, Any]], str]]:
        return {"list_files": self.list_files, "read_file": self.read_file,
                "grep": self.grep, "get_waveform": self.get_waveform}

    def schemas(self, final: dict[str, Any], names: Optional[list[str]] = None) -> list[dict[str, Any]]:
        names = names or list(TOOL_SCHEMAS)
        return [TOOL_SCHEMAS[n] for n in names] + [final]
