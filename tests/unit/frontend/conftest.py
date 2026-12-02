from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import gradio as gr
import httpx
import pytest
from pytest_mock import MockerFixture

from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.frontend.ui import build_ui
from tests.shared.factories.config import FrontendSettingsFactory
from tests.shared.factories.frontend import AnswerFactory, DatasetInfoFactory

BASE_URL = "http://backend.test"
TIMEOUT_S = 12.5
MAX_BYTES = 10
UI_MAX_BYTES = 1000


class RecordingTransport:
    """An httpx.MockTransport whose reply tests set; records every request it receives."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.response: httpx.Response | Exception = httpx.Response(200, json={})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.fixture
def transport() -> RecordingTransport:
    return RecordingTransport()


@pytest.fixture
async def http(transport: RecordingTransport) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        yield http


@pytest.fixture
def make_client(http: httpx.AsyncClient) -> Callable[[str], BackendClient]:
    return lambda base_url: BackendClient(base_url, TIMEOUT_S, http)


@pytest.fixture
def client(make_client: Callable[[str], BackendClient]) -> BackendClient:
    return make_client(BASE_URL)


@pytest.fixture
def backend(mocker: MockerFixture) -> Any:
    """An autospec BackendClient whose methods return factory-built models."""
    mock = mocker.create_autospec(BackendClient, instance=True)
    mock.upload_dataset.return_value = DatasetInfoFactory.build()
    mock.get_dataset.return_value = DatasetInfoFactory.build()
    mock.ask.return_value = AnswerFactory.build()
    return mock


@pytest.fixture
def csv_file(tmp_path: Path) -> Path:
    path = tmp_path / "data.csv"
    path.write_bytes(b"a" * MAX_BYTES)
    return path


@pytest.fixture
def charts_dir(tmp_path: Path) -> Path:
    return tmp_path / "charts"


@pytest.fixture
def demo(backend: Any, charts_dir: Path) -> gr.Blocks:
    return build_ui(backend, FrontendSettingsFactory.build(max_upload_bytes=UI_MAX_BYTES), charts_dir)
