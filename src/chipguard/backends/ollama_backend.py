"""Free local LLM backend using Ollama's native /api/chat tool calling API.

No API key, hosted inference, or Python SDK is required. Ollama runs locally.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Callable

from .base import Backend, BackendError

class OllamaBackend(Backend):
    name = "ollama"

    def __init__(self, model: str, max_steps: int = 10,
                 host: str = "http://127.0.0.1:11434", timeout_s: int = 180) -> None:
        super().__init__()
        self.model = model
        self.max_steps = max_steps
        self.host = host.rstrip("/")
        self.timeout_s = timeout_s

    @staticmethod
    def _convert_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        converted = []
        for tool in tools:
            converted.append({
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get("input_schema", {"type": "object", "properties": {}}),
                },
            })
        return converted

    def _chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "options": {"temperature": 0},
        }
        request = urllib.request.Request(
            self.host + "/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise BackendError(
                f"Cannot reach Ollama at {self.host}. Install/start Ollama and pull "
                f"the model '{self.model}'. Details: {exc}"
            ) from exc
        except TimeoutError as exc:
            raise BackendError(f"Ollama request timed out after {self.timeout_s}s") from exc

    def run(self, role: str, system: str, user: str, tools: list[dict[str, Any]],
            handlers: dict[str, Callable[[dict[str, Any]], str]], final_tool: str) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        ollama_tools = self._convert_tools(tools)
        for step in range(self.max_steps):
            response = self._chat(messages, ollama_tools)
            message = response.get("message", {})
            messages.append(message)
            content = message.get("content", "")
            if content:
                self.trace.append({"role": role, "step": step, "kind": "text", "text": content})
            calls = message.get("tool_calls") or []
            if not calls:
                messages.append({
                    "role": "user",
                    "content": f"Please finish by calling the {final_tool} tool with the required structured result.",
                })
                continue
            tool_results = []
            for call in calls:
                fn_data = call.get("function", {})
                name = fn_data.get("name", "")
                args = fn_data.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                if name == final_tool:
                    self.trace.append({"role": role, "step": step, "kind": "final", "input": args})
                    return dict(args)
                handler = handlers.get(name)
                try:
                    output = handler(dict(args)) if handler else f"unknown tool: {name}"
                except Exception as exc:
                    output = f"tool error: {exc}"
                self.trace.append({
                    "role": role, "step": step, "kind": "tool",
                    "name": name, "input": args, "output_chars": len(output),
                })
                tool_results.append({
                    "role": "tool",
                    "tool_name": name,
                    "content": output[:9000],
                })
            messages.extend(tool_results)
        raise BackendError(f"{role}: Ollama did not call {final_tool} after {self.max_steps} steps")
