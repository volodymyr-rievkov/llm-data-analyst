import json
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pytest_httpserver import HTTPServer
from werkzeug import Request, Response

from llm_data_analyst.backend.api.app import create_api
from llm_data_analyst.backend.api.deps import get_settings
from llm_data_analyst.backend.data.loader import load_csv
from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.domain.models import ToolContext
from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.main import create_app
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.frames import CsvFactory


@pytest.fixture
def sales_context() -> ToolContext:
    """A context built the way the app builds it: upload bytes, load, store, then read back by id."""
    settings = SettingsFactory.build()
    store = DatasetStore(settings.max_datasets, settings.dataset_ttl_s)
    dataset_id = store.add(load_csv(CsvFactory.ukrainian_sales(), settings.max_upload_bytes))
    return ToolContext(df=store.get(dataset_id), settings=settings)


@pytest.fixture
def mixed_context() -> ToolContext:
    """Six rows with every column kind and some empty cells, loaded and stored like an upload."""
    settings = SettingsFactory.build()
    columns: dict[str, list[Any]] = {
        "name": ["alpha", "beta", "gamma", "delta", "epsilon", ""],
        "flag": ["true", "false", "true", "", "false", "true"],
        "score": [1, 2, 3, 4, 100, ""],
        "other": [2, 4, 6, 8, 10, 12],
        "const": [5, 5, 5, 5, 5, 5],
        "when": ["2024-01-05", "2024-02-05", "2024-03-05", "2024-04-05", "", "2024-06-05"],
        "grp": ["x", "x", "y", "y", "y", "x"],
    }
    store = DatasetStore(settings.max_datasets, settings.dataset_ttl_s)
    dataset_id = store.add(load_csv(CsvFactory.build(columns), settings.max_upload_bytes))
    return ToolContext(df=store.get(dataset_id), settings=settings)


CHAT_PATH = "/openai/v1/chat/completions"
SLOW_REPLY_MAX_S = 5.0

FakeReply = dict[str, Any] | int | Callable[[Request], Response]


@dataclass(frozen=True)
class ReceivedRequest:
    body: dict[str, Any]
    headers: dict[str, str]


@dataclass
class FakeGroq:
    """A local stand-in for Groq's chat endpoint that serves a scripted sequence of replies."""

    server: HTTPServer
    requests: list[ReceivedRequest] = field(default_factory=list)

    @property
    def base_url(self) -> str:
        return self.server.url_for("/openai/v1")

    def reply(self, *replies: FakeReply) -> None:
        """A dict is a 200 JSON body, an int is an error status, a callable builds the response itself."""
        script = iter(replies)

        def handler(request: Request) -> Response:
            self.requests.append(ReceivedRequest(request.get_json(), dict(request.headers)))
            return _respond(next(script, 500), request)

        self.server.expect_request(CHAT_PATH, method="POST").respond_with_handler(handler)


def _respond(reply: FakeReply, request: Request) -> Response:
    if callable(reply):
        return reply(request)
    if isinstance(reply, int):
        return Response(json.dumps({"error": {"message": "fake error"}}), status=reply, content_type="application/json")
    return Response(json.dumps(reply), content_type="application/json")


@pytest.fixture
def fake_groq(httpserver: HTTPServer) -> FakeGroq:
    return FakeGroq(httpserver)


@pytest.fixture
def slow_reply() -> Iterator[Callable[[Request], Response]]:
    """A reply that stays silent until the test ends (the server handles one request at a time)."""
    release = threading.Event()

    def handler(request: Request) -> Response:
        release.wait(SLOW_REPLY_MAX_S)
        return Response("{}", content_type="application/json")

    yield handler
    release.set()


API_KEY = "gsk_frontend_integration_secret"
BASE_URL = "http://backend.test"
REQUEST_TIMEOUT_S = 5

type ClientMaker = Callable[[Callable[[httpx.Request], httpx.Response]], BackendClient]


@pytest.fixture
async def backend_client(fake_groq: FakeGroq) -> AsyncIterator[BackendClient]:
    """The real frontend client over the real backend app (lifespan entered), Groq faked."""
    settings = SettingsFactory.build(groq_base_url=fake_groq.base_url)
    app = create_api()
    app.dependency_overrides[get_settings] = lambda: settings
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        yield BackendClient(BASE_URL, REQUEST_TIMEOUT_S, http)


@pytest.fixture
async def make_client() -> AsyncIterator[ClientMaker]:
    """Builds a real client over an in-memory backend stub (a request handler); closes them afterwards."""
    opened: list[httpx.AsyncClient] = []

    def make(handler: Callable[[httpx.Request], httpx.Response]) -> BackendClient:
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        opened.append(http)
        return BackendClient(BASE_URL, REQUEST_TIMEOUT_S, http)

    yield make
    for http in opened:
        await http.aclose()


def record_and_reply(
    received_requests: list[httpx.Request], response: httpx.Response
) -> Callable[[httpx.Request], httpx.Response]:
    """A backend stub handler that records each request and answers with `response`."""

    def handle(request: httpx.Request) -> httpx.Response:
        received_requests.append(request)
        return response

    return handle


@pytest.fixture
def received_requests() -> list[httpx.Request]:
    return []


@pytest.fixture
def silent_backend_client(make_client: ClientMaker, received_requests: list[httpx.Request]) -> BackendClient:
    """A real client whose backend records requests; the pre-check tests assert it saw none."""
    return make_client(record_and_reply(received_requests, httpx.Response(200, json={})))


@pytest.fixture
def combined_app_client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:  # `with` runs the lifespans
        yield test_client
