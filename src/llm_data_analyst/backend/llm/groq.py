"""Groq chat-completions adapter (OpenAI-compatible API) that maps failures to domain errors."""

import asyncio
import logging
import math
from typing import Any

import httpx

from llm_data_analyst.backend.domain.errors import (
    InvalidApiKeyError,
    MalformedToolCallError,
    ProviderError,
    ProviderTimeoutError,
    RateLimitedError,
)
from llm_data_analyst.backend.domain.models import AssistantTurn, ToolCall
from llm_data_analyst.backend.llm.client import LLMMessage

logger = logging.getLogger(__name__)

_AUTH_STATUSES = {401, 403}
_RATE_LIMIT_STATUS = 429
_HTTP_ERROR_FLOOR = 400
_TOOL_USE_FAILED = "tool_use_failed"
_NOT_AVAILABLE = "n/a"
_REMAINING_TOKENS_HEADER = "x-ratelimit-remaining-tokens"


class GroqClient:
    def __init__(  # noqa: PLR0913
        self,
        http: httpx.AsyncClient,
        *,
        base_url: str,
        model: str,
        timeout: float,
        reasoning_effort: str | None = None,
        max_retry_wait_s: float = 0,
    ) -> None:
        self._http = http
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._model = model
        self._timeout = timeout
        self._reasoning_effort = reasoning_effort
        self._max_retry_wait_s = max_retry_wait_s

    async def complete(self, messages: list[LLMMessage], tools: list[dict[str, Any]], *, api_key: str) -> AssistantTurn:
        payload = self._payload(messages, tools)
        response = await self._post(payload, api_key)
        if _should_retry(response, self._max_retry_wait_s):
            await asyncio.sleep(_retry_after(response) or 0.0)
            response = await self._post(payload, api_key)
        _raise_for_status(response)
        turn = _parse_turn(response)
        _log_usage(response)
        return turn

    async def _post(self, payload: dict[str, Any], api_key: str) -> httpx.Response:
        try:
            return await self._http.post(
                self._url,
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
                timeout=self._timeout,
            )
        except httpx.TimeoutException:
            logger.warning("Groq call timed out")
            raise ProviderTimeoutError from None
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            logger.warning("Groq call failed: %s", type(exc).__name__)
            raise ProviderError from None

    def _payload(self, messages: list[LLMMessage], tools: list[dict[str, Any]]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": 0,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if self._reasoning_effort is not None:
            payload["reasoning_effort"] = self._reasoning_effort
        return payload


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status in _AUTH_STATUSES:
        raise InvalidApiKeyError from None
    if status == _RATE_LIMIT_STATUS:
        raise RateLimitedError(retry_after=_retry_after(response)) from None
    if status >= _HTTP_ERROR_FLOOR:
        if _error_code(response) == _TOOL_USE_FAILED:
            raise MalformedToolCallError from None
        logger.warning("Groq answered with status %s", status)
        raise ProviderError from None


def _error_code(response: httpx.Response) -> object:
    try:
        body: Any = response.json()
        return body["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return None


def _parse_turn(response: httpx.Response) -> AssistantTurn:
    try:
        body: Any = response.json()
        message = body["choices"][0]["message"]
        content = message.get("content")
        raw_calls = message.get("tool_calls") or []
        calls = _parse_tool_calls(raw_calls)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError from None
    if content is not None and not isinstance(content, str):
        raise ProviderError from None
    if not content and not calls:
        raise ProviderError from None
    return AssistantTurn(content=content, tool_calls=calls)


def _parse_tool_calls(raw_calls: list[Any]) -> list[ToolCall]:
    calls = [
        ToolCall(id=raw["id"], name=raw["function"]["name"], arguments=raw["function"]["arguments"])
        for raw in raw_calls
    ]
    for call in calls:
        if not all(isinstance(part, str) for part in (call.id, call.name, call.arguments)):
            raise TypeError
    return calls


def _retry_after(response: httpx.Response) -> float | None:
    """Seconds from the Retry-After header, or None when it is missing, not a number, negative or not finite."""
    try:
        seconds = float(response.headers["Retry-After"])
    except (KeyError, ValueError):
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _should_retry(response: httpx.Response, max_wait_s: float) -> bool:
    if response.status_code != _RATE_LIMIT_STATUS or max_wait_s <= 0:
        return False
    wait = _retry_after(response)
    return wait is not None and wait <= max_wait_s


def _log_usage(response: httpx.Response) -> None:
    """Log token counts only, never texts, headers or the key."""
    usage = _usage(response)
    details = usage.get("prompt_tokens_details")
    cached = details.get("cached_tokens") if isinstance(details, dict) else None
    logger.info(
        "Groq usage: prompt_tokens=%s completion_tokens=%s total_tokens=%s cached_tokens=%s remaining_tokens=%s",
        _shown(usage.get("prompt_tokens")),
        _shown(usage.get("completion_tokens")),
        _shown(usage.get("total_tokens")),
        _shown(cached),
        _shown(response.headers.get(_REMAINING_TOKENS_HEADER)),
    )


def _usage(response: httpx.Response) -> dict[str, Any]:
    usage = response.json().get("usage")
    return usage if isinstance(usage, dict) else {}


def _shown(value: object) -> object:
    return _NOT_AVAILABLE if value is None else value
