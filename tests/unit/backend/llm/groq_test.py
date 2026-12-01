import asyncio
import json
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock

import httpx
import pytest
from pytest_mock import MockerFixture

from llm_data_analyst.backend.domain import errors
from llm_data_analyst.backend.domain.models import AssistantTurn, ToolCall
from llm_data_analyst.backend.llm.groq import GroqClient
from tests.shared.factories.groq import GroqReplyFactory

if TYPE_CHECKING:
    from llm_data_analyst.backend.llm.client import LLMClient

BASE_URL = "https://groq.example/openai/v1"
MODEL = "test-model"
API_KEY = "gsk_super_secret_key"
MESSAGES = [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hi"}]
TOOLS = [{"type": "function", "function": {"name": "t", "description": "d", "parameters": {"type": "object"}}}]

Handler = Callable[[httpx.Request], httpx.Response]


def make_client(
    handler: Handler, *, base_url: str = BASE_URL, effort: str | None = None, max_retry_wait_s: float | None = None
) -> GroqClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    if max_retry_wait_s is None:
        return GroqClient(http, base_url=base_url, model=MODEL, timeout=12.5, reasoning_effort=effort)
    return GroqClient(
        http,
        base_url=base_url,
        model=MODEL,
        timeout=12.5,
        reasoning_effort=effort,
        max_retry_wait_s=max_retry_wait_s,
    )


def replying(status: int = 200, body: Any = None, *, raw: bytes | None = None) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if raw is not None:
            return httpx.Response(status, content=raw)
        return httpx.Response(status, json=body)

    return handler


async def ask(client: GroqClient) -> AssistantTurn:
    return await client.complete(MESSAGES, TOOLS, api_key=API_KEY)


async def test_sends_expected_request() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GroqReplyFactory.content("ok"))

    await ask(make_client(handler, base_url=BASE_URL + "/"))

    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == f"{BASE_URL}/chat/completions"
    assert request.headers["Authorization"] == f"Bearer {API_KEY}"
    assert json.loads(request.content) == {
        "model": MODEL,
        "messages": MESSAGES,
        "tools": TOOLS,
        "tool_choice": "auto",
        "temperature": 0,
    }


async def test_omits_tools_and_tool_choice_when_there_are_no_tools() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GroqReplyFactory.content("ok"))

    await make_client(handler).complete(MESSAGES, [], api_key=API_KEY)

    assert json.loads(seen[0].content) == {"model": MODEL, "messages": MESSAGES, "temperature": 0}


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
async def test_sends_reasoning_effort_when_configured(effort: str) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GroqReplyFactory.content("ok"))

    await ask(make_client(handler, effort=effort))

    assert json.loads(seen[0].content)["reasoning_effort"] == effort


async def test_omits_reasoning_effort_when_not_configured() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GroqReplyFactory.content("ok"))

    await ask(make_client(handler))

    assert "reasoning_effort" not in json.loads(seen[0].content)


async def test_passes_the_timeout_to_the_request() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GroqReplyFactory.content("ok"))

    await ask(make_client(handler))

    assert seen[0].extensions["timeout"]["read"] == 12.5


def test_satisfies_the_llm_port() -> None:
    client = make_client(replying(200, GroqReplyFactory.content("ok")))
    port: LLMClient = client  # mypy checks the Protocol

    assert port is client


async def test_content_only_reply() -> None:
    client = make_client(replying(200, GroqReplyFactory.content("the answer")))

    assert await ask(client) == AssistantTurn(content="the answer", tool_calls=[])


async def test_tool_calls_reply_with_null_content() -> None:
    body = GroqReplyFactory.tool_calls([("aggregate", {"group_by": "city"}), ("preview_rows", {})])

    turn = await ask(make_client(replying(200, body)))

    assert turn.content is None
    assert turn.tool_calls == [
        ToolCall(id="call_0", name="aggregate", arguments='{"group_by": "city"}'),
        ToolCall(id="call_1", name="preview_rows", arguments="{}"),
    ]


async def test_tool_calls_reply_with_absent_content() -> None:
    body = GroqReplyFactory.tool_calls([("preview_rows", {})])
    del body["choices"][0]["message"]["content"]

    turn = await ask(make_client(replying(200, body)))

    assert turn.content is None
    assert [call.name for call in turn.tool_calls] == ["preview_rows"]


async def test_tool_calls_reply_keeps_content_text() -> None:
    body = GroqReplyFactory.tool_calls([("preview_rows", {})], content="let me look")

    turn = await ask(make_client(replying(200, body)))

    assert turn.content == "let me look"


async def test_invalid_json_arguments_are_passed_through_raw() -> None:
    body = GroqReplyFactory.tool_calls([("aggregate", {})])
    body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "{not json"

    turn = await ask(make_client(replying(200, body)))

    assert turn.tool_calls[0].arguments == "{not json"


async def test_empty_tool_calls_list_means_a_plain_answer() -> None:
    body = GroqReplyFactory.content("done")
    body["choices"][0]["message"]["tool_calls"] = []

    assert await ask(make_client(replying(200, body))) == AssistantTurn(content="done", tool_calls=[])


@pytest.mark.parametrize(
    ("status", "error_cls"),
    [
        (401, errors.InvalidApiKeyError),
        (403, errors.InvalidApiKeyError),
        (429, errors.RateLimitedError),
        (400, errors.ProviderError),
        (404, errors.ProviderError),
        (413, errors.ProviderError),
        (422, errors.ProviderError),
        (424, errors.ProviderError),
        (500, errors.ProviderError),
        (503, errors.ProviderError),
    ],
)
async def test_translates_error_status(status: int, error_cls: type[Exception]) -> None:
    body = GroqReplyFactory.error(None, API_KEY)

    with pytest.raises(error_cls) as raised:
        await ask(make_client(replying(status, body)))

    assert type(raised.value) is error_cls


@pytest.mark.parametrize("status", [400, 422, 500])
async def test_tool_use_failed_is_a_malformed_tool_call(status: int) -> None:
    body = GroqReplyFactory.error("tool_use_failed", "bad call")

    with pytest.raises(errors.MalformedToolCallError):
        await ask(make_client(replying(status, body)))


@pytest.mark.parametrize(
    ("status", "error_cls"),
    [(401, errors.InvalidApiKeyError), (403, errors.InvalidApiKeyError), (429, errors.RateLimitedError)],
)
async def test_auth_and_rate_limit_win_over_tool_use_failed(status: int, error_cls: type[Exception]) -> None:
    body = GroqReplyFactory.error("tool_use_failed", "bad call")

    with pytest.raises(error_cls) as raised:
        await ask(make_client(replying(status, body)))

    assert type(raised.value) is error_cls


async def test_other_error_code_is_a_provider_error() -> None:
    body = GroqReplyFactory.error("something_else", "bad")

    with pytest.raises(errors.ProviderError) as raised:
        await ask(make_client(replying(400, body)))

    assert type(raised.value) is errors.ProviderError


@pytest.mark.parametrize("body", [b"not json", b"[]", b'"tool_use_failed"', b'{"error": "tool_use_failed"}'])
async def test_unreadable_error_body_is_a_provider_error(body: bytes) -> None:
    with pytest.raises(errors.ProviderError) as raised:
        await ask(make_client(replying(400, raw=body)))

    assert type(raised.value) is errors.ProviderError


def _without(key: str) -> Callable[[dict[str, Any]], None]:
    return lambda body: body["choices"][0]["message"].pop(key)


def _set_message(value: Any) -> Callable[[dict[str, Any]], None]:
    return lambda body: body["choices"][0].__setitem__("message", value)


def _set_call(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(body: dict[str, Any]) -> None:
        call = body["choices"][0]["message"]["tool_calls"][0]
        target = call["function"] if path in {"name", "arguments"} else call
        target[path] = value

    return mutate


def _set_message_field(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    return lambda body: body["choices"][0]["message"].__setitem__(key, value)


@pytest.mark.parametrize(
    "mutate",
    [
        _set_message(None),
        _set_message("oops"),
        _set_message({}),
        _set_message_field("content", ""),
        _set_message_field("content", 5),
        _set_message_field("content", None),
        _set_message_field("tool_calls", "oops"),
        _set_message_field("tool_calls", ["oops"]),
        _set_message_field("tool_calls", [{"id": "a", "function": "oops"}]),
        _set_message_field("tool_calls", [{"id": "a"}]),
    ],
)
async def test_bad_message_shape_is_a_provider_error(mutate: Callable[[dict[str, Any]], None]) -> None:
    body = GroqReplyFactory.content("text")
    mutate(body)

    with pytest.raises(errors.ProviderError):
        await ask(make_client(replying(200, body)))


@pytest.mark.parametrize(
    "mutate",
    [
        _set_call("arguments", {"a": 1}),
        _set_call("arguments", None),
        _set_call("id", 7),
        _set_call("id", None),
        _set_call("name", 7),
        _set_call("name", None),
    ],
)
async def test_bad_tool_call_shape_is_a_provider_error(mutate: Callable[[dict[str, Any]], None]) -> None:
    body = GroqReplyFactory.tool_calls([("aggregate", {})])
    mutate(body)

    with pytest.raises(errors.ProviderError):
        await ask(make_client(replying(200, body)))


async def test_empty_reply_without_tool_calls_is_a_provider_error() -> None:
    body = GroqReplyFactory.content(None)
    del body["choices"][0]["message"]["content"]

    with pytest.raises(errors.ProviderError):
        await ask(make_client(replying(200, body)))


@pytest.mark.parametrize(
    "raw",
    [b"not json", b"[]", b"{}", b'{"choices": []}', b'{"choices": ["oops"]}', b'{"choices": [{}]}', b'{"choices": {}}'],
)
async def test_unusable_body_is_a_provider_error(raw: bytes) -> None:
    with pytest.raises(errors.ProviderError):
        await ask(make_client(replying(200, raw=raw)))


@pytest.mark.parametrize(
    ("raised", "error_cls"),
    [
        (httpx.ReadTimeout("slow"), errors.ProviderTimeoutError),
        (httpx.ConnectTimeout("slow"), errors.ProviderTimeoutError),
        (httpx.ConnectError("down"), errors.ProviderError),
        (httpx.RemoteProtocolError("bad"), errors.ProviderError),
        (httpx.InvalidURL("bad"), errors.ProviderError),
    ],
)
async def test_translates_transport_errors(raised: Exception, error_cls: type[Exception]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise raised

    with pytest.raises(error_cls) as caught:
        await ask(make_client(handler))

    assert type(caught.value) is error_cls


def _raise(exc: Exception) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    return handler


@pytest.mark.parametrize(
    "handler",
    [
        replying(401, raw=API_KEY.encode()),
        replying(500, raw=API_KEY.encode()),
        replying(429, raw=API_KEY.encode()),
        replying(400, GroqReplyFactory.error("tool_use_failed", API_KEY)),
        replying(200, GroqReplyFactory.content(None)),
        _raise(httpx.ConnectError(API_KEY)),
        _raise(httpx.ReadTimeout(API_KEY)),
    ],
)
async def test_key_and_body_never_appear_in_errors_or_logs(handler: Handler, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG), pytest.raises(errors.AnalystError) as raised:
        await ask(make_client(handler))

    assert API_KEY not in str(raised.value)
    assert API_KEY not in raised.value.detail
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__
    assert API_KEY not in caplog.text


async def test_failures_are_logged_with_status_or_class_only(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING), pytest.raises(errors.ProviderError):
        await ask(make_client(replying(502, raw=b"secret body")))

    assert "502" in caplog.text
    assert "secret body" not in caplog.text


async def test_transport_failures_are_logged_with_the_class_only(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING), pytest.raises(errors.ProviderError):
        await ask(make_client(_raise(httpx.ConnectError("private detail"))))

    assert "ConnectError" in caplog.text
    assert "private detail" not in caplog.text


def _rate_limited(retry_after: str | None) -> httpx.Response:
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    return httpx.Response(429, headers=headers, json=GroqReplyFactory.error(None, "slow down"))


class Sequence:
    """A handler that answers with the given responses in order and records every request."""

    def __init__(self, *responses: httpx.Response) -> None:
        self._responses = iter(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return next(self._responses)


@pytest.fixture
def sleep(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch.object(asyncio, "sleep", new_callable=AsyncMock)


async def test_retries_once_after_the_retry_after_wait(sleep: AsyncMock) -> None:
    handler = Sequence(_rate_limited("3"), httpx.Response(200, json=GroqReplyFactory.content("ok")))

    turn = await ask(make_client(handler, max_retry_wait_s=10))

    assert turn == AssistantTurn(content="ok", tool_calls=[])
    sleep.assert_awaited_once_with(3.0)
    assert len(handler.requests) == 2


async def test_retry_equal_to_the_limit_is_allowed(sleep: AsyncMock) -> None:
    handler = Sequence(_rate_limited("10"), httpx.Response(200, json=GroqReplyFactory.content("ok")))

    await ask(make_client(handler, max_retry_wait_s=10))

    sleep.assert_awaited_once_with(10.0)


async def test_retry_after_zero_retries_without_waiting(sleep: AsyncMock) -> None:
    handler = Sequence(_rate_limited("0"), httpx.Response(200, json=GroqReplyFactory.content("ok")))

    await ask(make_client(handler, max_retry_wait_s=10))

    sleep.assert_awaited_once_with(0.0)
    assert len(handler.requests) == 2


async def test_retry_reuses_the_same_payload_and_key(sleep: AsyncMock) -> None:
    handler = Sequence(_rate_limited("1"), httpx.Response(200, json=GroqReplyFactory.content("ok")))

    await ask(make_client(handler, effort="low", max_retry_wait_s=10))

    first, second = handler.requests
    assert first.content == second.content
    assert first.headers["Authorization"] == second.headers["Authorization"] == f"Bearer {API_KEY}"
    assert sleep.await_count == 1


async def test_second_rate_limit_is_raised_after_exactly_two_requests(sleep: AsyncMock) -> None:
    handler = Sequence(_rate_limited("2"), _rate_limited("7"))

    with pytest.raises(errors.RateLimitedError) as raised:
        await ask(make_client(handler, max_retry_wait_s=10))

    assert raised.value.retry_after == 7.0
    assert len(handler.requests) == 2
    sleep.assert_awaited_once_with(2.0)


async def test_another_failure_of_the_retry_uses_the_normal_mapping(sleep: AsyncMock) -> None:
    handler = Sequence(_rate_limited("2"), httpx.Response(500))

    with pytest.raises(errors.ProviderError):
        await ask(make_client(handler, max_retry_wait_s=10))

    assert sleep.await_count == 1


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("11", 11.0),
        ("10.5", 10.5),
        (None, None),
        ("soon", None),
        ("-1", None),
        ("inf", None),
        ("nan", None),
        ("", None),
    ],
)
async def test_no_retry_when_wait_is_unknown_or_too_long(
    sleep: AsyncMock, header: str | None, expected: float | None
) -> None:
    handler = Sequence(_rate_limited(header))

    with pytest.raises(errors.RateLimitedError) as raised:
        await ask(make_client(handler, max_retry_wait_s=10))

    assert raised.value.retry_after == expected
    assert len(handler.requests) == 1
    sleep.assert_not_awaited()


@pytest.mark.parametrize("header", ["0", "1"])
async def test_a_limit_of_zero_never_retries(sleep: AsyncMock, header: str) -> None:
    handler = Sequence(_rate_limited(header))

    with pytest.raises(errors.RateLimitedError) as raised:
        await ask(make_client(handler, max_retry_wait_s=0))

    assert raised.value.retry_after == float(header)
    assert len(handler.requests) == 1
    sleep.assert_not_awaited()


async def test_default_client_never_retries(sleep: AsyncMock) -> None:
    handler = Sequence(_rate_limited("1"))

    with pytest.raises(errors.RateLimitedError):
        await ask(make_client(handler))

    assert len(handler.requests) == 1
    sleep.assert_not_awaited()


USAGE_LOGGER = "llm_data_analyst.backend.llm.groq"


def _with_usage(body: dict[str, Any], usage: Any) -> dict[str, Any]:
    body["usage"] = usage
    return body


async def _usage_records(response: httpx.Response, caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    with caplog.at_level(logging.INFO, logger=USAGE_LOGGER):
        await ask(make_client(lambda _: response))
    return [record for record in caplog.records if record.name == USAGE_LOGGER]


async def test_usage_is_logged_with_the_four_numbers_and_the_remaining_tokens(caplog: pytest.LogCaptureFixture) -> None:
    usage = {
        "prompt_tokens": 2900,
        "completion_tokens": 120,
        "total_tokens": 3020,
        "prompt_tokens_details": {"cached_tokens": 2048},
    }
    body = _with_usage(GroqReplyFactory.content("ok"), usage)
    response = httpx.Response(200, headers={"x-ratelimit-remaining-tokens": "4980"}, json=body)

    records = await _usage_records(response, caplog)

    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    message = records[0].getMessage()
    for part in ("prompt_tokens=2900", "completion_tokens=120", "total_tokens=3020", "cached_tokens=2048"):
        assert part in message
    assert "remaining_tokens=4980" in message


async def test_usage_log_shows_na_when_usage_and_header_are_absent(caplog: pytest.LogCaptureFixture) -> None:
    records = await _usage_records(httpx.Response(200, json=GroqReplyFactory.content("ok")), caplog)

    message = records[0].getMessage()
    assert message.count("n/a") == 5
    assert "=n/a" in message


async def test_usage_log_shows_na_for_the_missing_parts_only(caplog: pytest.LogCaptureFixture) -> None:
    body = _with_usage(GroqReplyFactory.content("ok"), {"prompt_tokens": 10, "total_tokens": 12})

    message = (await _usage_records(httpx.Response(200, json=body), caplog))[0].getMessage()

    assert "prompt_tokens=10" in message
    assert "total_tokens=12" in message
    assert message.count("n/a") == 3


@pytest.mark.parametrize("usage", ["oops", 5, None, [], {"prompt_tokens_details": "oops"}])
async def test_unreadable_usage_is_logged_as_na_and_never_fails_the_call(
    caplog: pytest.LogCaptureFixture, usage: Any
) -> None:
    body = _with_usage(GroqReplyFactory.content("ok"), usage)

    records = await _usage_records(httpx.Response(200, json=body), caplog)

    assert records[0].getMessage().count("n/a") == 5


async def test_usage_log_never_holds_texts_or_the_key(caplog: pytest.LogCaptureFixture) -> None:
    body = _with_usage(GroqReplyFactory.content("secret reply text"), {"prompt_tokens": 1})
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)))
    client = GroqClient(http, base_url=BASE_URL, model=MODEL, timeout=1)
    messages = [{"role": "user", "content": "private question text"}]

    with caplog.at_level(logging.DEBUG):
        await client.complete(messages, TOOLS, api_key=API_KEY)

    for secret in ("secret reply text", "private question text", API_KEY, "Bearer"):
        assert secret not in caplog.text


async def test_nothing_is_logged_as_usage_when_the_call_fails(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger=USAGE_LOGGER), pytest.raises(errors.ProviderError):
        await ask(make_client(replying(500, raw=b"x")))

    assert "prompt_tokens" not in caplog.text
