"""Offline backend that replays recorded agent answers (deterministic CI / demo without an API key).

It exercises the whole pipeline - patch guardrails, lint, recompilation and multi-seed re-validation are
all real - only the language-model call is replaced by a recorded answer.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from .base import Backend, BackendError


class ReplayBackend(Backend):
    name = "replay"

    def __init__(self, fixture: str | Path) -> None:
        super().__init__()
        p = Path(fixture)
        if not p.exists():
            raise BackendError(f"replay fixture not found: {p}")
        self.data = json.loads(p.read_text())
        self.counters: dict[str, int] = {}

    def run(self, role: str, system: str, user: str, tools: list[dict[str, Any]],
            handlers: dict[str, Callable[[dict[str, Any]], str]], final_tool: str) -> dict[str, Any]:
        answers = self.data.get(role) or []
        if not answers:
            raise BackendError(f"replay fixture has no '{role}' answers")
        i = self.counters.get(role, 0)
        self.counters[role] = i + 1
        ans = answers[min(i, len(answers) - 1)]
        self.trace.append(dict(role=role, kind="replay", index=i, input=ans))
        return dict(ans)
