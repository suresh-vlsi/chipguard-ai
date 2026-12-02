from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable


class BackendError(RuntimeError):
    pass


class Backend(ABC):
    """An agent runtime: given a role prompt and tools, returns the arguments of the final tool call."""

    name = "abstract"

    def __init__(self) -> None:
        self.trace: list[dict[str, Any]] = []      # audit log of every model/tool exchange

    @abstractmethod
    def run(self, role: str, system: str, user: str, tools: list[dict[str, Any]],
            handlers: dict[str, Callable[[dict[str, Any]], str]], final_tool: str) -> dict[str, Any]:
        ...
