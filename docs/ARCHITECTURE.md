# Architecture

## Stages and data flow

| stage | module | input | output |
|---|---|---|---|
| Verify | `agents/verifier.py`, `tools/sim.py` | RTL files, design descriptor, seeds | `VerifyReport` (lint, per-seed `SimResult`, failure signature) |
| Evidence | `tools/log_parser.py`, `tools/vcd.py`, `agents/debugger.py` | sim logs + VCD | grouped failures, pre-edge cycle table around first failure |
| Diagnose | `agents/debugger.py` | spec, RTL, SVA, evidence | `Diagnosis` (category, summary, explanation, file+lines, confidence, evidence) |
| Fix | `agents/fixer.py` | diagnosis, RTL, history of failed attempts | `Patch` (search/replace edits + rationale) |
| Guard | `tools/patcher.py` | patch, editable RTL texts | applied files + unified diff, or rejection reason |
| Validate | `pipeline.py` | patched RTL | `Attempt` status: REJECTED / LINT_FAIL / COMPILE_FAIL / SIM_FAIL / VALIDATED |
| Report | `report.py`, `bench.py` | everything | `report.md/json`, `fix.patch`, bench scoreboard |

## Why the agents are structured this way

* **Two narrow agents, not one.** Diagnosis and repair have different inputs and failure modes. Separating them
  gives an inspectable intermediate artefact (the diagnosis), lets the fixer be re-run with feedback without redoing
  the investigation, and makes diagnosis quality measurable independently (category + localisation in `bench`).
* **Tool use for investigation, forced structured output for decisions.** Read-only tools (`read_file`, `grep`,
  `get_waveform`) let the debugger pull more evidence when the initial prompt is not enough; `submit_diagnosis` /
  `submit_patch` have JSON schemas, so downstream code never parses prose. On the last allowed step `tool_choice` forces
  the submit tool.
* **The simulator is the judge.** The LLM never decides whether a fix is correct; only lint + compile + multi-seed
  simulation against spec-derived checkers can mark an attempt VALIDATED.
* **Each attempt starts from the original RTL**, not from the previous failed patch, so a bad attempt cannot compound.
  The failed diff and its remaining failure signature are passed to the fixer as history.

## Failure signature

Testbench/SVA output is reduced to groups keyed by (kind, check name) with first time and count, sorted by first
occurrence. The earliest failure is usually the root symptom; later ones are downstream corruption. The primary failure
selects which seed's VCD is excerpted.

## Waveform excerpt

`tools/vcd.py` parses the VCD (scopes, timescale, vectors) and renders one row per clock cycle with each signal sampled
*just before* the rising edge - the value flops and concurrent assertions see - for the 8 cycles leading up to and
including the failing edge. The `get_waveform` tool lets the model request other windows or signal globs.

## Extending

* **New simulator:** subclass `tools/sim.Simulator` (`lint`, `build`, `run`); keep the `[TB_*]/[SVA_*]` contract.
* **New model/provider:** subclass `backends/base.Backend.run`.
* **Formal validation:** add a stage after VALIDATED that runs SymbiYosys on the same properties.
* **Coverage-driven loop:** if a patched design passes but coverage is low, add an agent that writes new directed tests
  (into a separate, non-protected test directory) and re-run validation.
