"""Cloud inference backend using Sarvam Token Factory chat completions."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Callable

from .base import Backend, BackendError


class SarvamBackend(Backend):
    name = "sarvam"

    def __init__(
        self,
        model: str = "glm5.3",
        max_steps: int = 10,
        api_key: str | None = None,
        base_url: str = "https://api.sarvam.ai/v2",
        timeout_s: int = 180,
    ) -> None:
        super().__init__()
        self.model = model
        self.max_steps = max_steps
        self.api_key = api_key or os.environ.get("SARVAM_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

        if not self.api_key:
            raise BackendError(
                "SARVAM_API_KEY is missing. Set it as an environment variable."
            )

    @staticmethod
    def _convert_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get(
                        "input_schema",
                        {"type": "object", "properties": {}},
                    ),
                },
            }
            for tool in tools
        ]

    def _chat(self, messages: list[dict[str, Any]],
              tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "parallel_tool_calls": False,
            "temperature": 1,
            "max_tokens": 4096,
            "reasoning_effort": "high",
            "stream": False,
        }

        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "api-subscription-key": self.api_key,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout_s
            ) as response:
                data = json.loads(response.read().decode("utf-8"))

            choices = data.get("choices") or []
            if not choices:
                raise BackendError("Sarvam returned no completion choices.")

            return choices[0]

        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1200]
            if exc.code == 403:
                raise BackendError(
                    "Sarvam authentication failed. Check SARVAM_API_KEY "
                    "and account access."
                ) from exc
            if exc.code == 429:
                raise BackendError(
                    "Sarvam rate limit or quota reached. Check your account credits."
                ) from exc
            raise BackendError(
                f"Sarvam API returned HTTP {exc.code}: {detail}"
            ) from exc

        except urllib.error.URLError as exc:
            raise BackendError(
                f"Cannot reach Sarvam API: {exc.reason}"
            ) from exc

        except TimeoutError as exc:
            raise BackendError(
                f"Sarvam request timed out after {self.timeout_s}s."
            ) from exc

    def run(
        self,
        role: str,
        system: str,
        user: str,
        tools: list[dict[str, Any]],
        handlers: dict[str, Callable[[dict[str, Any]], str]],
        final_tool: str,
    ) -> dict[str, Any]:

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

        sarvam_tools = self._convert_tools(tools)

        for step in range(self.max_steps):
            choice = self._chat(messages, sarvam_tools)
            message = choice.get("message") or {}
            messages.append(message)

            content = message.get("content")
            if content:
                self.trace.append({
                    "role": role,
                    "step": step,
                    "kind": "text",
                    "text": content,
                })

            calls = message.get("tool_calls") or []

            if not calls:
                if choice.get("finish_reason") == "length":
                    raise BackendError(
                        f"{role}: Sarvam response reached its token limit."
                    )
                messages.append({
                    "role": "user",
                    "content": (
                        f"Finish by calling the {final_tool} tool "
                        "with the required structured result."
                    ),
                })
                continue

            for call in calls:
                fn = call.get("function") or {}
                name = fn.get("name", "")
                raw_args = fn.get("arguments") or {}

                if isinstance(raw_args, str):
                    try:
                        args = json.loads(raw_args)
                    except json.JSONDecodeError as exc:
                        raise BackendError(
                            f"Sarvam returned invalid JSON arguments for {name}."
                        ) from exc
                else:
                    args = raw_args

                if not isinstance(args, dict):
                    raise BackendError(
                        f"Sarvam returned invalid arguments for {name}."
                    )

                if name == final_tool:
                    self.trace.append({
                        "role": role,
                        "step": step,
                        "kind": "final",
                        "input": args,
                    })
                    return dict(args)

                handler = handlers.get(name)
                try:
                    output = (
                        handler(dict(args))
                        if handler
                        else f"unknown tool: {name}"
                    )
                except Exception as exc:
                    output = f"tool error: {exc}"

                self.trace.append({
                    "role": role,
                    "step": step,
                    "kind": "tool",
                    "name": name,
                    "input": args,
                    "output_chars": len(output),
                })

                messages.append({
                    "role": "tool",
                    "tool_call_id": call.get("id", ""),
                    "content": str(output)[:9000],
                })

        raise BackendError(
            f"{role}: Sarvam did not call {final_tool} "
            f"after {self.max_steps} steps."
        )
