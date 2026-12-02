import unittest

from chipguard.backends.ollama_backend import OllamaBackend
from chipguard.backends.base import BackendError


class OllamaLoop(unittest.TestCase):
    def backend(self, script, steps=4):
        b = OllamaBackend("test-model", max_steps=steps)
        b.responses = list(script)
        b.calls = []
        def fake_chat(messages, tools):
            b.calls.append((messages.copy(), tools))
            return b.responses.pop(0)
        b._chat = fake_chat
        return b

    def test_tool_then_final(self):
        b = self.backend([
            {"message": {"role": "assistant", "content": "inspect", "tool_calls": [
                {"function": {"name": "read_file", "arguments": {"path": "x"}}}
            ]}},
            {"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "submit_diagnosis", "arguments": {"summary": "s"}}}
            ]}},
        ])
        seen = []
        tools = [{"name": "read_file", "description": "read", "input_schema": {
            "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]
        }}]
        out = b.run("debugger", "sys", "user", tools,
                    {"read_file": lambda a: seen.append(a) or "FILE"}, "submit_diagnosis")
        self.assertEqual(out, {"summary": "s"})
        self.assertEqual(seen, [{"path": "x"}])
        self.assertEqual(b.calls[1][0][-1]["content"], "FILE")

    def test_tool_error_is_returned_not_raised(self):
        b = self.backend([
            {"message": {"role": "assistant", "tool_calls": [
                {"function": {"name": "boom", "arguments": {}}}
            ]}},
            {"message": {"role": "assistant", "tool_calls": [
                {"function": {"name": "fin", "arguments": {"ok": 1}}}
            ]}},
        ])
        def boom(_):
            raise ValueError("bad")
        self.assertEqual(b.run("r", "s", "u", [], {"boom": boom}, "fin"), {"ok": 1})
        self.assertIn("tool error: bad", b.calls[1][0][-1]["content"])

    def test_gives_up_without_final_tool(self):
        b = self.backend([{"message": {"role": "assistant", "content": "thinking"}}] * 2, steps=2)
        with self.assertRaises(BackendError):
            b.run("r", "s", "u", [], {}, "fin")


if __name__ == "__main__":
    unittest.main()
