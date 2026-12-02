"""The use cases with the real backend client; the backend itself is an in-memory HTTP stub."""

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.assets import SAMPLE_CSV
from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.frontend.errors import InvalidInputError, RequestFailedError
from llm_data_analyst.frontend.handlers import ask_question, load_dataset
from tests.integration.conftest import API_KEY, ClientMaker
from tests.shared.factories.api import AnswerResponseFactory, DatasetResponseFactory, ErrorResponseFactory
from tests.shared.png import png_size

MAX_BYTES = 5_000_000
QUESTION = "How many rows?"


@pytest.fixture
def received() -> list[httpx.Request]:
    return []


def _reply(received: list[httpx.Request], response: httpx.Response) -> Callable[[httpx.Request], httpx.Response]:
    def handle(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return response

    return handle


def _read(path: str) -> bytes:
    return Path(path).read_bytes()


async def test_load_dataset_sends_the_sample_and_returns_the_summary(
    make_client: ClientMaker, received: list[httpx.Request]
) -> None:
    body = DatasetResponseFactory.build(rows=200)
    client = make_client(_reply(received, httpx.Response(200, json=body)))

    loaded = await load_dataset(SAMPLE_CSV, client, MAX_BYTES)

    (request,) = received
    assert SAMPLE_CSV.read_bytes() in request.content
    assert loaded.dataset_id == body["dataset_id"]
    assert "200 rows" in loaded.summary


async def test_ask_question_writes_the_chart_file_and_sends_the_trimmed_key(
    make_client: ClientMaker, received: list[httpx.Request], tmp_path: Path
) -> None:
    body = AnswerResponseFactory.build(answer="Done.", charts=[AnswerResponseFactory.chart(id=3)])
    client = make_client(_reply(received, httpx.Response(200, json=body)))

    result = await ask_question(f" {QUESTION} ", f" {API_KEY}\n", "ds1", [], client, tmp_path)

    (request,) = received
    assert request.headers["X-Groq-Api-Key"] == API_KEY
    (chart_entry,) = [e for e in result.entries if e.image_path]
    assert chart_entry.image_path is not None
    assert Path(chart_entry.image_path).name == "chart_3.png"
    assert png_size(_read(chart_entry.image_path)) == (1, 1)


async def test_a_backend_error_surfaces_with_the_user_message(make_client: ClientMaker, tmp_path: Path) -> None:
    body = ErrorResponseFactory.build(code="rate_limited")
    client = make_client(lambda request: httpx.Response(429, json=body))

    with pytest.raises(RequestFailedError) as caught:
        await ask_question(QUESTION, API_KEY, "ds1", [], client, tmp_path)

    assert caught.value.message == texts.MSG_RATE_LIMITED


@pytest.fixture
def silent_client(make_client: ClientMaker, received: list[httpx.Request]) -> BackendClient:
    """A real client whose backend records requests; the pre-check tests assert it saw none."""
    return make_client(_reply(received, httpx.Response(200, json={})))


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
    silent_client: BackendClient, received: list[httpx.Request], case: tuple[str, str | None, str, str]
) -> None:
    key, dataset_id, question, message = case
    with pytest.raises(InvalidInputError) as caught:
        await ask_question(question, key, dataset_id, [], silent_client, Path("unused"))

    assert caught.value.message == message
    assert received == []


@pytest.mark.parametrize(
    "case",  # (file name, size in bytes, expected message)
    [("data.txt", 3, texts.MSG_NOT_CSV), ("big.csv", 11, texts.MSG_FILE_TOO_LARGE)],
)
async def test_a_rejected_file_sends_no_request(
    silent_client: BackendClient, received: list[httpx.Request], tmp_path: Path, case: tuple[str, int, str]
) -> None:
    name, size, message = case
    path = tmp_path / name
    path.write_bytes(b"a" * size)

    with pytest.raises(InvalidInputError) as caught:
        await load_dataset(path, silent_client, 10)

    assert caught.value.message == message
    assert received == []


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
