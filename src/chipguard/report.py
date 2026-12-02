"""Human + machine readable run reports."""
from __future__ import annotations

import json
from pathlib import Path

from .models import RunReport

STATUS_NOTE = {
    "FIXED": "Bug found, explained, patched and the patched RTL passed lint and every validation seed.",
    "NOT_FIXED": "A bug was found but no validated fix was produced within the attempt budget.",
    "NO_BUG_FOUND": "All seeds passed with no assertion or scoreboard failures.",
    "BUILD_BROKEN": "The design did not lint/compile, so it could not be verified.",
}


def render_markdown(r: RunReport) -> str:
    L: list[str] = [f"# CHIPGUARD report - `{r.design}`", "",
                    f"**Status: {r.status}** - {STATUS_NOTE.get(r.status, '')}", "",
                    f"Backend: `{r.backend}` | elapsed: {r.elapsed_s:.1f}s", ""]
    sig = (r.initial or {}).get("signature", [])
    if sig:
        L += ["## 1. Verification failures (before repair)", "",
              "| kind | check | first t (ns) | count | message |", "|---|---|---|---|---|"]
        L += [f"| {g['kind']} | `{g['name']}` | {g['first_time_ns']} | {g['count']} | {g['message'][:120]} |" for g in sig]
        L.append("")
    if r.waveform_excerpt:
        L += ["## 2. Waveform evidence", "", "```", r.waveform_excerpt, "```", ""]
    if r.diagnosis:
        d = r.diagnosis
        L += ["## 3. Diagnosis", "", f"- **Category:** {d.root_cause_category}", f"- **Summary:** {d.summary}",
              f"- **Location:** `{d.suspect_file}` lines {d.suspect_lines}", f"- **Confidence:** {d.confidence:.2f}", "",
              d.explanation, ""]
        if d.evidence:
            L += ["**Evidence**", ""] + [f"- {e}" for e in d.evidence] + [""]
    if r.attempts:
        L += ["## 4. Repair attempts", ""]
        for a in r.attempts:
            L += [f"### Attempt {a.index} - {a.status}", "", f"*{a.patch.rationale}*", "", f"{a.detail}", ""]
            if a.diff:
                L += ["```diff", a.diff.rstrip(), "```", ""]
            if a.sim:
                ok = sum(1 for s in a.sim if s["passed"])
                L += [f"Validation: {ok}/{len(a.sim)} seeds passed, {a.lint_warnings} lint warnings.", ""]
    if r.final_diff:
        L += ["## 5. Final validated patch", "", "```diff", r.final_diff.rstrip(), "```", ""]
    return "\n".join(L)


def write_reports(r: RunReport, run_dir: Path) -> None:
    (run_dir / "report.json").write_text(json.dumps(r.to_dict(), indent=2, default=str))
    (run_dir / "report.md").write_text(render_markdown(r))
