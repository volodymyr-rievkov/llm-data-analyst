import os
from pathlib import Path
from unittest.mock import MagicMock

import gradio as gr
import httpx
import pytest
from fastapi import FastAPI
from pytest_mock import MockerFixture

from llm_data_analyst import main
from llm_data_analyst.backend.api.app import create_api
from llm_data_analyst.frontend.config import FrontendSettings
from tests.shared.factories.config import FrontendSettingsFactory
from tests.unit.mocks import FakeClock


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    """Start from the defaults: no ANALYST_* variables and an empty working dir (so no .env)."""
    for name in [n for n in os.environ if n.startswith("ANALYST_")]:
        monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)
    return monkeypatch


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def main_api(mocker: MockerFixture) -> FastAPI:
    built = create_api()
    mocker.patch.object(main, "create_api", return_value=built)
    return built


@pytest.fixture
def main_settings(mocker: MockerFixture) -> FrontendSettings:
    built = FrontendSettingsFactory.build()
    mocker.patch.object(main, "get_frontend_settings", return_value=built)
    return built


@pytest.fixture
def main_in_process_settings(mocker: MockerFixture) -> FrontendSettings:
    built = FrontendSettingsFactory.build(backend_url=None)
    mocker.patch.object(main, "get_frontend_settings", return_value=built)
    return built


@pytest.fixture
def main_build_ui(mocker: MockerFixture) -> MagicMock:
    return mocker.patch.object(main, "build_ui", return_value=gr.Blocks())


@pytest.fixture
def main_charts_dir(mocker: MockerFixture) -> Path:
    path = Path("charts-test-dir")
    mocker.patch.object(main, "charts_dir", return_value=path)
    return path


@pytest.fixture
def main_backend_client(mocker: MockerFixture) -> MagicMock:
    return mocker.patch.object(main, "BackendClient")


@pytest.fixture
def main_asgi_transport(mocker: MockerFixture) -> MagicMock:
    return mocker.patch.object(httpx, "ASGITransport", wraps=httpx.ASGITransport)
