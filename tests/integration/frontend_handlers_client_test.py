"""The use cases with the real backend client; the backend itself is an in-memory HTTP stub."""

from pathlib import Path

import httpx
import pytest

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.assets import SAMPLE_CSV
from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.frontend.errors import InvalidInputError, RequestFailedError
from llm_data_analyst.frontend.handlers import (
    CHART_SUFFIX_CHARS,
    ask_question,
    chart_file_stem,
    load_dataset,
    restore_dataset,
)
from tests.integration.conftest import API_KEY, ClientMaker, record_and_reply
from tests.shared.factories.api import AnswerResponseFactory, DatasetResponseFactory, ErrorResponseFactory
from tests.shared.png import png_size

MAX_BYTES = 5_000_000
QUESTION = "How many rows?"


def _read(path: str) -> bytes:
    return Path(path).read_bytes()


async def test_load_dataset_sends_the_sample_and_returns_the_summary(
    make_client: ClientMaker, received_requests: list[httpx.Request]
) -> None:
    body = DatasetResponseFactory.build(rows=200)
    client = make_client(record_and_reply(received_requests, httpx.Response(200, json=body)))

    loaded = await load_dataset(SAMPLE_CSV, client, MAX_BYTES)

    (request,) = received_requests
    assert SAMPLE_CSV.read_bytes() in request.content
    assert loaded.dataset_id == body["dataset_id"]
    assert "200 rows" in loaded.summary


async def test_restore_dataset_reads_the_stored_dataset_with_one_get(
    make_client: ClientMaker, received_requests: list[httpx.Request]
) -> None:
    body = DatasetResponseFactory.build(dataset_id="ds1", rows=200)
    client = make_client(record_and_reply(received_requests, httpx.Response(200, json=body)))

    loaded = await restore_dataset("ds1", client)

    assert [(r.method, r.url.path) for r in received_requests] == [("GET", "/api/v1/datasets/ds1")]
    assert loaded.dataset_id == "ds1"
    assert "200 rows" in loaded.summary
    assert loaded.preview_headers == [c["name"] for c in body["columns"]]


async def test_ask_question_writes_the_chart_file_and_sends_the_trimmed_key(
    make_client: ClientMaker, received_requests: list[httpx.Request], tmp_path: Path
) -> None:
    chart = AnswerResponseFactory.chart(id=3)
    body = AnswerResponseFactory.build(answer="Done.", charts=[chart])
    client = make_client(record_and_reply(received_requests, httpx.Response(200, json=body)))

    result = await ask_question(f" {QUESTION} ", f" {API_KEY}\n", "ds1", [], client, tmp_path)

    (request,) = received_requests
    assert request.headers["X-Groq-Api-Key"] == API_KEY
    (chart_entry,) = [e for e in result.entries if e.image_path]
    assert chart_entry.image_path is not None
    saved = Path(chart_entry.image_path)
    assert saved.name == f"{chart_file_stem(chart['title'])}_{saved.parent.name[:CHART_SUFFIX_CHARS]}.png"
    assert png_size(_read(chart_entry.image_path)) == (1, 1)


async def test_a_backend_error_surfaces_with_the_user_message(make_client: ClientMaker, tmp_path: Path) -> None:
    body = ErrorResponseFactory.build(code="rate_limited")
    client = make_client(lambda request: httpx.Response(429, json=body))

    with pytest.raises(RequestFailedError) as caught:
        await ask_question(QUESTION, API_KEY, "ds1", [], client, tmp_path)

    assert caught.value.message == texts.MSG_RATE_LIMITED


@pytest.mark.parametrize(
    "case",  # (key, dataset_id, question, expected message)
    [
        ("  ", "ds1", QUESTION, texts.MSG_ENTER_KEY),
        ("gsk abc", "ds1", QUESTION, texts.MSG_CHECK_KEY),
        (API_KEY, None, QUESTION, texts.MSG_NO_DATASET),
        (API_KEY, "ds1", "  ", texts.MSG_EMPTY_QUESTION),
    ],
)
async def test_a_failed_pre_check_sends_no_request(
    silent_backend_client: BackendClient, received_requests: list[httpx.Request], case: tuple[str, str | None, str, str]
) -> None:
    key, dataset_id, question, message = case
    with pytest.raises(InvalidInputError) as caught:
        await ask_question(question, key, dataset_id, [], silent_backend_client, Path("unused"))

    assert caught.value.message == message
    assert received_requests == []


@pytest.mark.parametrize(
    "case",  # (file name, size in bytes, expected message)
    [("data.txt", 3, texts.MSG_NOT_CSV), ("big.csv", 11, texts.MSG_FILE_TOO_LARGE)],
)
async def test_a_rejected_file_sends_no_request(
    silent_backend_client: BackendClient,
    received_requests: list[httpx.Request],
    tmp_path: Path,
    case: tuple[str, int, str],
) -> None:
    name, size, message = case
    path = tmp_path / name
    path.write_bytes(b"a" * size)

    with pytest.raises(InvalidInputError) as caught:
        await load_dataset(path, silent_backend_client, 10)

    assert caught.value.message == message
    assert received_requests == []


async def test_the_rate_limit_wait_reaches_the_user(make_client: ClientMaker, tmp_path: Path) -> None:
    body = ErrorResponseFactory.build(code="rate_limited")
    client = make_client(lambda request: httpx.Response(429, json=body, headers={"Retry-After": "7"}))

    with pytest.raises(RequestFailedError) as caught:
        await ask_question(QUESTION, API_KEY, "ds1", [], client, tmp_path)

    assert caught.value.message == texts.MSG_RATE_LIMITED_WAIT.format(seconds=7)


@pytest.mark.parametrize("response", [httpx.Response(200, text="not json"), httpx.Response(200, json=[1])])
async def test_a_malformed_success_body_gives_the_generic_message(
    make_client: ClientMaker, tmp_path: Path, response: httpx.Response
) -> None:
    client = make_client(lambda request: response)

    with pytest.raises(RequestFailedError) as caught:
        await ask_question(QUESTION, API_KEY, "ds1", [], client, tmp_path)

    assert caught.value.message == texts.MSG_GENERIC


async def test_an_unreachable_backend_gives_the_generic_message(make_client: ClientMaker, tmp_path: Path) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(RequestFailedError) as caught:
        await ask_question(QUESTION, API_KEY, "ds1", [], make_client(refuse), tmp_path)

    assert caught.value.message == texts.MSG_GENERIC
