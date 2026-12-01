import json
from typing import Any


class GroqReplyFactory:
    """Builds plain dicts shaped like Groq's chat-completions JSON."""

    @staticmethod
    def content(text: str | None) -> dict[str, Any]:
        message = {"role": "assistant", "content": text, "reasoning": "private thoughts"}
        return {"choices": [{"index": 0, "finish_reason": "stop", "message": message}]}

    @staticmethod
    def tool_calls(calls: list[tuple[str, dict[str, Any]]], *, content: str | None = None) -> dict[str, Any]:
        wire = [
            {"id": f"call_{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
            for i, (name, args) in enumerate(calls)
        ]
        message = {"role": "assistant", "content": content, "reasoning": "private thoughts", "tool_calls": wire}
        return {"choices": [{"index": 0, "finish_reason": "tool_calls", "message": message}]}

    @staticmethod
    def error(code: str | None, message: str) -> dict[str, Any]:
        error: dict[str, Any] = {"message": message, "type": "invalid_request_error"}
        if code is not None:
            error["code"] = code
        return {"error": error}
