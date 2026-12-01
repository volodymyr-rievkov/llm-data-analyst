import asyncio

import httpx
import pytest
from fastapi import FastAPI
from pytest_mock import MockerFixture
from starlette.requests import Request

from llm_data_analyst.backend.agent.loop import run_agent
from llm_data_analyst.backend.api.deps import (
    get_agent,
    get_api_key,
    get_http_client,
    get_llm_client,
    get_store,
)
from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.domain.errors import InvalidApiKeyError, MissingApiKeyError, RateLimitedError
from llm_data_analyst.backend.llm.groq import GroqClient
from tests.shared.factories.chat import ChatMessageFactory
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.groq import GroqReplyFactory


def _request(app: FastAPI) -> Request:
    return Request({"type": "http", "app": app})


def test_http_client_comes_from_app_state() -> None:
    app = FastAPI()
    app.state.http_client = httpx.AsyncClient()

    assert get_http_client(_request(app)) is app.state.http_client


def test_store_comes_from_app_state() -> None:
    app = FastAPI()
    app.state.store = DatasetStore(1, 1)

    assert get_store(_request(app)) is app.state.store


def test_agent_runner_is_the_agent_loop() -> None:
    assert get_agent() is run_agent


@pytest.mark.parametrize(("setting", "sent"), [("low", "low"), ("high", "high"), ("none", None)])
async def test_llm_client_uses_settings(mocker: MockerFixture, setting: str, sent: str | None) -> None:
    settings = SettingsFactory.build(
        groq_base_url="http://groq.test/v1", model="m-1", llm_timeout_s=7.0, reasoning_effort=setting
    )
    http = httpx.AsyncClient()
    response = httpx.Response(
        200, json=GroqReplyFactory.content("ok"), request=httpx.Request("POST", "http://groq.test")
    )
    post = mocker.patch.object(http, "post", return_value=response)
    message = ChatMessageFactory.build()

    client = get_llm_client(settings, http)
    await client.complete([{"role": message.role, "content": message.content}], [], api_key="k")

    assert isinstance(client, GroqClient)
    assert post.await_args is not None
    assert post.await_args.args == ("http://groq.test/v1/chat/completions",)
    assert post.await_args.kwargs["json"]["model"] == "m-1"
    assert post.await_args.kwargs["json"].get("reasoning_effort") == sent
    assert post.await_args.kwargs["timeout"] == 7.0


def _rate_limited_response() -> httpx.Response:
    request = httpx.Request("POST", "http://groq.test")
    return httpx.Response(429, headers={"Retry-After": "2"}, request=request)


async def test_llm_client_retries_a_rate_limit_within_the_setting(mocker: MockerFixture) -> None:
    settings = SettingsFactory.build(groq_base_url="http://groq.test/v1", rate_limit_retry_max_s=5.0)
    http = httpx.AsyncClient()
    ok = httpx.Response(200, json=GroqReplyFactory.content("ok"), request=httpx.Request("POST", "http://groq.test"))
    post = mocker.patch.object(http, "post", side_effect=[_rate_limited_response(), ok])
    sleep = mocker.patch.object(asyncio, "sleep", new_callable=mocker.AsyncMock)

    await get_llm_client(settings, http).complete([], [], api_key="k")

    assert post.await_count == 2
    sleep.assert_awaited_once_with(2.0)


async def test_llm_client_never_retries_when_the_setting_is_zero(mocker: MockerFixture) -> None:
    settings = SettingsFactory.build(groq_base_url="http://groq.test/v1", rate_limit_retry_max_s=0.0)
    http = httpx.AsyncClient()
    post = mocker.patch.object(http, "post", return_value=_rate_limited_response())

    with pytest.raises(RateLimitedError):
        await get_llm_client(settings, http).complete([], [], api_key="k")

    assert post.await_count == 1


@pytest.mark.parametrize(
    ("header", "expected"), [("abc", "abc"), ("  abc \n", "abc"), ("gsk_é".replace("é", "e"), "gsk_e")]
)
def test_api_key_comes_from_header_stripped(header: str, expected: str) -> None:
    assert get_api_key(header) == expected


@pytest.mark.parametrize("header", ["", "   ", "\t\n", None])
def test_blank_or_missing_key_raises(header: str | None) -> None:
    with pytest.raises(MissingApiKeyError):
        get_api_key(header)


@pytest.mark.parametrize("header", ["kéy", "ключ", "k\u00e9y-ok"])
def test_non_ascii_key_raises(header: str) -> None:
    with pytest.raises(InvalidApiKeyError):
        get_api_key(header)
