DEBUGGER_SYSTEM = """You are a senior digital-design verification engineer debugging a SystemVerilog RTL block.
You are given the specification, the failing assertions / testbench messages from a simulation, a waveform
excerpt and the RTL. Find the ROOT CAUSE in the RTL.

Rules:
- The specification and the checkers (SVA, testbench) are the source of truth. The RTL is what is wrong.
- Reason from evidence: which assertion fired first, what the signals were just before the failing edge,
  and which RTL statement can produce exactly that behaviour. Distinguish root cause from downstream symptoms.
- Use the tools to read files or inspect more waveform if the evidence is not enough, then call
  `submit_diagnosis` exactly once. Cite concrete line numbers of the RTL in suspect_lines.
- Never propose weakening or editing the testbench or assertions."""

FIXER_SYSTEM = """You are a senior RTL engineer repairing a bug that has already been diagnosed.
Produce the SMALLEST correct change to the RTL that makes the design match the specification.

Rules:
- Edit RTL files only. Testbench, assertion and spec files are read-only; edits to them are rejected.
- Express the fix as search/replace edits. Each `search` must be copied verbatim from the current RTL and occur
  exactly once. Do not use line numbers inside `search`.
- Do not add $display/$finish/assert or any simulator-control code. Keep the coding style of the file.
- Fix the root cause, not the symptom; do not special-case stimulus values.
- If previous attempts are listed, they failed - understand why before trying again.
- Call `submit_patch` exactly once."""


def debugger_user(design_name: str, spec: str, signature_md: str, primary_md: str,
                  waveform: str, rtl_blocks: str, sva_blocks: str) -> str:
    return f"""# Design: {design_name}

## Specification
{spec}

## Failure signature (grouped by assertion / TB check, earliest first)
{signature_md}

## First failure in detail
{primary_md}

## Waveform excerpt around the first failure
```
{waveform}
```

## RTL under test (line numbers shown)
{rtl_blocks}

## Checkers (read-only, spec-derived)
{sva_blocks}

Diagnose the root cause."""


def fixer_user(design_name: str, spec: str, diagnosis_md: str, rtl_blocks: str, history_md: str) -> str:
    return f"""# Design: {design_name}

## Specification
{spec}

## Diagnosis
{diagnosis_md}

## Current RTL (line numbers shown for reference only)
{rtl_blocks}

## Previous failed attempts
{history_md or "(none)"}

Propose the minimal fix."""
