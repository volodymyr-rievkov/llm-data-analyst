from collections.abc import Callable

import httpx
import pytest

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.frontend.errors import DatasetExpiredError, RequestFailedError
from llm_data_analyst.frontend.models import Answer, DatasetInfo
from tests.shared.factories.api import AnswerResponseFactory, DatasetResponseFactory, ErrorResponseFactory
from tests.unit.frontend.conftest import BASE_URL, TIMEOUT_S, RecordingTransport

API_KEY = "gsk_frontend_secret"
MESSAGES = [{"role": "user", "content": "How many rows?"}]
CSV = b"city,qty\nLviv,1\n"


async def test_upload_sends_a_multipart_file_field(client: BackendClient, transport: RecordingTransport) -> None:
    transport.response = httpx.Response(200, json=DatasetResponseFactory.build())

    await client.upload_dataset("sales.csv", CSV)

    request = transport.requests[0]
    assert request.method == "POST"
    assert str(request.url) == f"{BASE_URL}/api/v1/datasets"
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b'name="file"; filename="sales.csv"' in request.content
    assert b"Content-Type: text/csv" in request.content
    assert CSV in request.content


async def test_upload_returns_the_parsed_dataset(client: BackendClient, transport: RecordingTransport) -> None:
    body = DatasetResponseFactory.build()
    transport.response = httpx.Response(200, json=body)

    info = await client.upload_dataset("sales.csv", CSV)

    assert isinstance(info, DatasetInfo)
    assert info.dataset_id == body["dataset_id"]
    assert info.rows == body["rows"]


async def test_ask_sends_the_key_header_the_body_and_the_quoted_id(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(200, json=AnswerResponseFactory.build())

    await client.ask("a/b c", MESSAGES, API_KEY)

    request = transport.requests[0]
    assert request.url.raw_path == b"/api/v1/datasets/a%2Fb%20c/messages"
    assert request.headers["X-Groq-Api-Key"] == API_KEY
    assert request.read() == b'{"messages":[{"role":"user","content":"How many rows?"}]}'


async def test_ask_returns_the_parsed_answer(client: BackendClient, transport: RecordingTransport) -> None:
    body = AnswerResponseFactory.build(charts=[AnswerResponseFactory.chart()])
    transport.response = httpx.Response(200, json=body)

    answer = await client.ask("ds1", MESSAGES, API_KEY)

    assert isinstance(answer, Answer)
    assert answer.answer == body["answer"]
    assert len(answer.charts) == 1


async def test_the_key_is_only_in_its_header(client: BackendClient, transport: RecordingTransport) -> None:
    transport.response = httpx.Response(200, json=AnswerResponseFactory.build())

    await client.ask("ds1", MESSAGES, API_KEY)

    request = transport.requests[0]
    assert API_KEY.encode() not in request.content
    assert API_KEY not in str(request.url)
    assert [name for name, value in request.headers.items() if API_KEY in value] == ["x-groq-api-key"]


async def test_a_trailing_slash_in_the_base_url_is_dropped(
    make_client: Callable[[str], BackendClient], transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(200, json=DatasetResponseFactory.build())

    await make_client(BASE_URL + "/").upload_dataset("sales.csv", CSV)

    assert str(transport.requests[0].url) == f"{BASE_URL}/api/v1/datasets"


async def test_the_timeout_is_passed_on(client: BackendClient, transport: RecordingTransport) -> None:
    transport.response = httpx.Response(200, json=DatasetResponseFactory.build())

    await client.upload_dataset("sales.csv", CSV)

    assert transport.requests[0].extensions["timeout"]["read"] == TIMEOUT_S


async def test_get_dataset_sends_a_bare_get_to_the_quoted_id(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(200, json=DatasetResponseFactory.build())

    await client.get_dataset("a/b c")

    request = transport.requests[0]
    assert request.method == "GET"
    assert request.url.raw_path == b"/api/v1/datasets/a%2Fb%20c"
    assert request.content == b""
    assert "x-groq-api-key" not in request.headers
    assert request.extensions["timeout"]["read"] == TIMEOUT_S


async def test_get_dataset_returns_the_parsed_dataset(client: BackendClient, transport: RecordingTransport) -> None:
    body = DatasetResponseFactory.build()
    transport.response = httpx.Response(200, json=body)

    info = await client.get_dataset(body["dataset_id"])

    assert isinstance(info, DatasetInfo)
    assert info.dataset_id == body["dataset_id"]
    assert info.rows == body["rows"]


async def test_upload_and_ask_still_send_post(client: BackendClient, transport: RecordingTransport) -> None:
    transport.response = httpx.Response(200, json=DatasetResponseFactory.build())
    await client.upload_dataset("sales.csv", CSV)
    transport.response = httpx.Response(200, json=AnswerResponseFactory.build())
    await client.ask("ds1", MESSAGES, API_KEY)

    assert [r.method for r in transport.requests] == ["POST", "POST"]


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("missing_api_key", texts.MSG_CHECK_KEY),
        ("invalid_api_key", texts.MSG_CHECK_KEY),
        ("file_too_large", texts.MSG_FILE_TOO_LARGE),
        ("invalid_csv", texts.MSG_INVALID_CSV),
        ("message_too_long", texts.MSG_TOO_LONG),
        ("rate_limited", texts.MSG_RATE_LIMITED),
        ("provider_error", texts.MSG_PROVIDER_ERROR),
        ("provider_timeout", texts.MSG_PROVIDER_TIMEOUT),
        ("agent_timeout", texts.MSG_AGENT_TIMEOUT),
        ("internal_error", texts.MSG_GENERIC),
        ("invalid_request", texts.MSG_GENERIC),
        ("some_new_code", texts.MSG_GENERIC),
    ],
)
async def test_error_code_becomes_a_user_message(
    client: BackendClient, transport: RecordingTransport, code: str, message: str
) -> None:
    transport.response = httpx.Response(422, json=ErrorResponseFactory.build(code=code))

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, API_KEY)

    assert caught.value.message == message
    assert not isinstance(caught.value, DatasetExpiredError)


async def test_error_codes_map_to_exactly_the_text_table(client: BackendClient, transport: RecordingTransport) -> None:
    for code, message in texts.ERROR_MESSAGES.items():
        if code in {"rate_limited", "dataset_not_found"}:
            continue
        transport.response = httpx.Response(400, json=ErrorResponseFactory.build(code=code))
        with pytest.raises(RequestFailedError) as caught:
            await client.ask("ds1", MESSAGES, API_KEY)
        assert caught.value.message == message


async def test_dataset_not_found_is_a_dataset_expired_error(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(404, json=ErrorResponseFactory.build(code="dataset_not_found"))

    with pytest.raises(DatasetExpiredError) as caught:
        await client.ask("ds1", MESSAGES, API_KEY)

    assert caught.value.message == texts.MSG_DATASET_EXPIRED


async def test_get_dataset_not_found_is_a_dataset_expired_error(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(404, json=ErrorResponseFactory.build(code="dataset_not_found"))

    with pytest.raises(DatasetExpiredError) as caught:
        await client.get_dataset("ds1")

    assert caught.value.message == texts.MSG_DATASET_EXPIRED


async def test_get_dataset_other_error_code_is_not_a_dataset_expired_error(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(500, json=ErrorResponseFactory.build(code="internal_error"))

    with pytest.raises(RequestFailedError) as caught:
        await client.get_dataset("ds1")

    assert caught.value.message == texts.MSG_GENERIC
    assert not isinstance(caught.value, DatasetExpiredError)


async def test_get_dataset_malformed_body_gives_the_generic_message(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(200, json={"dataset_id": "ds1"})

    with pytest.raises(RequestFailedError) as caught:
        await client.get_dataset("ds1")

    assert caught.value.message == texts.MSG_GENERIC


async def test_get_dataset_network_failure_gives_the_generic_message(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.ConnectError("refused")

    with pytest.raises(RequestFailedError) as caught:
        await client.get_dataset("ds1")

    assert caught.value.message == texts.MSG_GENERIC


async def test_rate_limit_with_a_retry_after_names_the_wait(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(
        429, json=ErrorResponseFactory.build(code="rate_limited"), headers={"Retry-After": "7"}
    )

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, API_KEY)

    assert caught.value.message == texts.MSG_RATE_LIMITED_WAIT.format(seconds=7)


@pytest.mark.parametrize("retry_after", ["0", "abc", "1.5", "-3", ""])
async def test_rate_limit_with_an_unusable_retry_after_is_generic_wait(
    client: BackendClient, transport: RecordingTransport, retry_after: str
) -> None:
    transport.response = httpx.Response(
        429, json=ErrorResponseFactory.build(code="rate_limited"), headers={"Retry-After": retry_after}
    )

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, API_KEY)

    assert caught.value.message == texts.MSG_RATE_LIMITED


async def test_rate_limit_without_a_retry_after_is_generic_wait(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(429, json=ErrorResponseFactory.build(code="rate_limited"))

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, API_KEY)

    assert caught.value.message == texts.MSG_RATE_LIMITED


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(502, text="<html>Bad gateway</html>"),
        httpx.Response(500, json=["not", "an", "object"]),
        httpx.Response(500, json={"detail": "no code field"}),
        httpx.Response(500, json={"code": 42, "detail": "code is not a string"}),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=["not", "an", "object"]),
        httpx.Response(200, json={"unexpected": "shape"}),
    ],
    ids=["html", "json-list", "no-code", "code-not-string", "ok-not-json", "ok-not-object", "ok-wrong-shape"],
)
async def test_unusable_response_gives_the_generic_message(
    client: BackendClient, transport: RecordingTransport, response: httpx.Response
) -> None:
    transport.response = response

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, API_KEY)

    assert caught.value.message == texts.MSG_GENERIC


async def test_a_malformed_upload_body_gives_the_generic_message(
    client: BackendClient, transport: RecordingTransport
) -> None:
    transport.response = httpx.Response(200, json={"dataset_id": "ds1"})

    with pytest.raises(RequestFailedError) as caught:
        await client.upload_dataset("sales.csv", CSV)

    assert caught.value.message == texts.MSG_GENERIC


async def test_invalid_base64_in_a_chart_gives_the_generic_message(
    client: BackendClient, transport: RecordingTransport
) -> None:
    chart = AnswerResponseFactory.chart() | {"png_base64": "***"}
    transport.response = httpx.Response(200, json=AnswerResponseFactory.build() | {"charts": [chart]})

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, API_KEY)

    assert caught.value.message == texts.MSG_GENERIC


@pytest.mark.parametrize(
    "error",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow"), httpx.InvalidURL("bad")],
    ids=["connect", "timeout", "invalid-url"],
)
async def test_network_failure_gives_the_generic_message(
    client: BackendClient, transport: RecordingTransport, error: Exception
) -> None:
    transport.response = error

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, API_KEY)

    assert caught.value.message == texts.MSG_GENERIC


async def test_the_key_never_reaches_the_error_of_a_network_failure(
    client: BackendClient, transport: RecordingTransport
) -> None:
    key = "gsk_secret_ключ"
    transport.response = httpx.ConnectError(f"failed for {key}")

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, key)

    assert key not in caught.value.message
    assert key not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__


async def test_a_non_ascii_key_gives_the_generic_message_without_the_key(
    client: BackendClient, transport: RecordingTransport
) -> None:
    key = "gsk_secret_ключ"

    with pytest.raises(RequestFailedError) as caught:
        await client.ask("ds1", MESSAGES, key)

    assert caught.value.message == texts.MSG_GENERIC
    assert key not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__
    assert transport.requests == []
