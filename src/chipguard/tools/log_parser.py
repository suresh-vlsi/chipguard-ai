"""Turn raw simulator output into structured failures.

Testbenches and SVA checkers print machine-readable marker lines:

    [SVA_FAIL] name=<assertion> t=<ns> scope=<hier> msg=<free text>
    [TB_FAIL]  kind=<kind> t=<ns> msg=<free text>
    [TB_PASS]  ...
"""
from __future__ import annotations

import re

from ..models import Failure

_KV = re.compile(r"(\w+)=(\S+)")
_MARK = re.compile(r"^\s*\[(SVA_FAIL|TB_FAIL|TB_PASS|TB_DONE)\]\s*(.*)$")
_VERILATOR_ERR = re.compile(r"^%Error(?:-\w+)?:\s*(.*)$")


def _parse_marker(body: str) -> tuple[dict[str, str], str]:
    head, _, msg = body.partition(" msg=")
    return dict(_KV.findall(head)), msg.strip()


def parse_sim_log(text: str) -> tuple[list[Failure], bool]:
    """Return (failures, saw_tb_pass)."""
    failures: list[Failure] = []
    saw_pass = False
    for line in text.splitlines():
        m = _MARK.match(line)
        if m:
            tag, body = m.groups()
            if tag == "TB_PASS":
                saw_pass = True
            elif tag in ("SVA_FAIL", "TB_FAIL"):
                kv, msg = _parse_marker(body)
                t = int(kv["t"]) if kv.get("t", "").isdigit() else None
                if tag == "SVA_FAIL":
                    failures.append(Failure("sva", kv.get("name", "unknown_assertion"), t, msg, line.strip()))
                else:
                    kind = kv.get("kind", "tb_fail")
                    failures.append(Failure("timeout" if kind == "timeout" else "tb", kind, t, msg, line.strip()))
            continue
        e = _VERILATOR_ERR.match(line)
        if e and "Exiting due to" not in e.group(1):
            failures.append(Failure("compile", "compile_error", None, e.group(1).strip(), line.strip()))
    return failures, saw_pass


def parse_lint(text: str) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    for line in text.splitlines():
        if line.startswith("%Error") and "Exiting due to" not in line:
            errors.append(line.strip())
        elif line.startswith("%Warning"):
            warnings.append(line.strip())
    return errors, warnings
