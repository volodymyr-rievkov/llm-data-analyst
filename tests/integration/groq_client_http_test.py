"""Real `GroqClient` over real HTTP against a local fake Groq server."""

import json
from collections.abc import AsyncIterator, Callable

import httpx
import pytest
from werkzeug import Request, Response

from llm_data_analyst.backend.domain import errors
from llm_data_analyst.backend.domain.models import AssistantTurn, ToolCall
from llm_data_analyst.backend.llm.groq import GroqClient
from tests.integration.conftest import FakeGroq
from tests.shared.factories.groq import GroqReplyFactory

API_KEY = "gsk_integration_secret"
MODEL = "stub-model"
TIMEOUT_S = 0.3
MESSAGES = [{"role": "user", "content": "hi"}]
TOOLS = [{"type": "function", "function": {"name": "t", "description": "d", "parameters": {"type": "object"}}}]


@pytest.fixture
async def groq_client(fake_groq: FakeGroq) -> AsyncIterator[GroqClient]:
    async with httpx.AsyncClient() as http:
        yield GroqClient(http, base_url=fake_groq.base_url, model=MODEL, timeout=TIMEOUT_S, reasoning_effort="low")


async def test_plain_answer_and_request_shape(groq_client: GroqClient, fake_groq: FakeGroq) -> None:
    fake_groq.reply(GroqReplyFactory.content("the answer"))

    turn = await groq_client.complete(MESSAGES, TOOLS, api_key=API_KEY)

    assert turn == AssistantTurn(content="the answer", tool_calls=[])
    received = fake_groq.requests[0]
    assert received.headers["Authorization"] == f"Bearer {API_KEY}"
    assert received.body == {
        "model": MODEL,
        "messages": MESSAGES,
        "tools": TOOLS,
        "tool_choice": "auto",
        "temperature": 0,
        "reasoning_effort": "low",
    }


async def test_tool_call_reply(groq_client: GroqClient, fake_groq: FakeGroq) -> None:
    fake_groq.reply(GroqReplyFactory.tool_calls([("aggregate", {"group_by": "city"})]))

    turn = await groq_client.complete(MESSAGES, TOOLS, api_key=API_KEY)

    assert turn.content is None
    assert turn.tool_calls == [ToolCall(id="call_0", name="aggregate", arguments='{"group_by": "city"}')]


@pytest.mark.parametrize(
    ("status", "error_cls"),
    [(401, errors.InvalidApiKeyError), (429, errors.RateLimitedError), (500, errors.ProviderError)],
)
async def test_error_status_becomes_domain_error(
    groq_client: GroqClient, fake_groq: FakeGroq, status: int, error_cls: type[errors.AnalystError]
) -> None:
    fake_groq.reply(status)

    with pytest.raises(error_cls) as raised:
        await groq_client.complete(MESSAGES, TOOLS, api_key=API_KEY)

    assert type(raised.value) is error_cls


async def test_tool_use_failed_becomes_malformed_tool_call(groq_client: GroqClient, fake_groq: FakeGroq) -> None:
    fake_groq.reply(lambda _: _json_response(400, GroqReplyFactory.error("tool_use_failed", "bad call")))

    with pytest.raises(errors.MalformedToolCallError):
        await groq_client.complete(MESSAGES, TOOLS, api_key=API_KEY)


async def test_slow_reply_becomes_provider_timeout(
    groq_client: GroqClient, fake_groq: FakeGroq, slow_reply: Callable[[Request], Response]
) -> None:
    fake_groq.reply(slow_reply)

    with pytest.raises(errors.ProviderTimeoutError):
        await groq_client.complete(MESSAGES, TOOLS, api_key=API_KEY)


def _json_response(status: int, body: dict[str, object], *, headers: dict[str, str] | None = None) -> Response:
    return Response(json.dumps(body), status=status, content_type="application/json", headers=headers)


async def test_rate_limit_with_retry_after_zero_is_retried_once(fake_groq: FakeGroq) -> None:
    fake_groq.reply(
        lambda _: _json_response(429, GroqReplyFactory.error(None, "slow down"), headers={"Retry-After": "0"}),
        GroqReplyFactory.content("after the retry"),
    )
    async with httpx.AsyncClient() as http:
        client = GroqClient(http, base_url=fake_groq.base_url, model=MODEL, timeout=TIMEOUT_S, max_retry_wait_s=5)

        turn = await client.complete(MESSAGES, TOOLS, api_key=API_KEY)

    assert turn == AssistantTurn(content="after the retry", tool_calls=[])
    assert len(fake_groq.requests) == 2
    assert fake_groq.requests[0].body == fake_groq.requests[1].body
