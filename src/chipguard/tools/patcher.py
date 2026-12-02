"""Guard-railed patch application.

The agent proposes search/replace edits. Before anything is simulated we enforce:
  * only RTL source files of the design may be edited (never testbench / SVA / spec),
  * every ``search`` block must match exactly once (whitespace-insensitive fallback must be unique too),
  * the edit must stay small (``max_changed_lines``),
  * the replacement may not introduce simulator control or checker-spoofing constructs
    ($finish, $stop, $fatal, [TB_*]/[SVA_*] markers, assertions, file/system calls).
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..models import DesignSpec, Patch

FORBIDDEN = [
    r"\$finish", r"\$stop", r"\$fatal", r"\$error", r"\$system", r"\$fopen", r"\$fwrite",
    r"\[TB_", r"\[SVA_", r"\bassert\b", r"\bassume\b", r"`include", r"\$display", r"\$write",
    r"\bdisable\s+fork\b",
]


@dataclass
class PatchOutcome:
    ok: bool
    reason: str = ""
    new_files: dict[str, str] = field(default_factory=dict)   # rel path -> new text
    diff: str = ""
    changed_lines: int = 0


def _norm_line(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip())


def _apply_edit(text: str, search: str, replace: str) -> tuple[Optional[str], str]:
    if not search.strip():
        return None, "empty search block"
    n = text.count(search)
    if n == 1:
        return text.replace(search, replace), ""
    if n > 1:
        return None, f"search block matches {n} places; make it more specific"
    # whitespace-insensitive, line-aligned fallback
    lines = text.split("\n")
    s_lines = [_norm_line(x) for x in search.strip("\n").split("\n")]
    hits = [i for i in range(len(lines) - len(s_lines) + 1)
            if [_norm_line(x) for x in lines[i:i + len(s_lines)]] == s_lines]
    if len(hits) == 1:
        i = hits[0]
        indent = re.match(r"\s*", lines[i]).group(0)
        rep = replace.strip("\n").split("\n")
        rep = [rep[0] if rep[0].startswith(indent) else indent + rep[0].lstrip()] + rep[1:]
        return "\n".join(lines[:i] + rep + lines[i + len(s_lines):]), ""
    if len(hits) > 1:
        return None, "search block (whitespace-insensitive) is ambiguous"
    return None, "search block not found in file"


def apply_patch(patch: Patch, design: DesignSpec, current: dict[str, str],
                max_changed_lines: int = 40) -> PatchOutcome:
    """``current`` maps each editable RTL rel-path to its current text."""
    if not patch.edits:
        return PatchOutcome(False, "patch contains no edits")
    new = dict(current)
    for e in patch.edits:
        rel = Path(e.file).as_posix().lstrip("./")
        if rel in {Path(p).as_posix() for p in design.protected}:
            return PatchOutcome(False, f"guardrail: '{rel}' is a protected testbench/assertion file")
        if rel not in new:
            return PatchOutcome(False, f"guardrail: '{rel}' is not an editable RTL file of this design "
                                       f"(editable: {sorted(new)})")
        added = e.replace if e.search not in e.replace else e.replace.replace(e.search, "")
        for pat in FORBIDDEN:
            if re.search(pat, added) and not re.search(pat, e.search):
                return PatchOutcome(False, f"guardrail: replacement introduces forbidden construct /{pat}/")
        out, why = _apply_edit(new[rel], e.search, e.replace)
        if out is None:
            return PatchOutcome(False, f"edit to '{rel}' failed: {why}")
        new[rel] = out

    diff_parts, changed = [], 0
    for rel, txt in new.items():
        if txt == current[rel]:
            continue
        d = list(difflib.unified_diff(current[rel].splitlines(keepends=True), txt.splitlines(keepends=True),
                                      fromfile=f"a/{rel}", tofile=f"b/{rel}"))
        changed += sum(1 for l in d if (l.startswith("+") or l.startswith("-")) and not l.startswith(("+++", "---")))
        diff_parts.append("".join(d))
    if changed == 0:
        return PatchOutcome(False, "patch does not change any file")
    if changed > max_changed_lines:
        return PatchOutcome(False, f"guardrail: patch changes {changed} lines (limit {max_changed_lines})")
    return PatchOutcome(True, "", new, "".join(diff_parts), changed)
