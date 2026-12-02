from pathlib import Path
from unittest.mock import MagicMock

import gradio as gr
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

from llm_data_analyst import main
from llm_data_analyst.frontend.config import FrontendSettings


def http_client_of(backend_client: MagicMock) -> httpx.AsyncClient:
    http = backend_client.call_args.args[2]
    assert isinstance(http, httpx.AsyncClient)
    return http


@pytest.mark.usefixtures("main_charts_dir", "main_settings", "main_build_ui")
def test_create_app_serves_the_api_and_mounts_the_ui_at_the_root(mocker: MockerFixture, main_api: FastAPI) -> None:
    mount = mocker.patch.object(gr, "mount_gradio_app", wraps=gr.mount_gradio_app)

    app = main.create_app()

    mount.assert_called_once_with(main_api, main.build_ui.return_value, path="/")  # type: ignore[attr-defined]
    assert {"/api/health", "/api/v1/datasets"} <= set(app.openapi()["paths"])


@pytest.mark.usefixtures("main_api")
def test_configured_backend_url_is_called_over_the_network(
    main_build_ui: MagicMock,
    main_backend_client: MagicMock,
    main_asgi_transport: MagicMock,
    main_settings: FrontendSettings,
    main_charts_dir: Path,
) -> None:
    main.create_app()

    main_backend_client.assert_called_once_with(
        main_settings.backend_url, main_settings.request_timeout_s, http_client_of(main_backend_client)
    )
    main_build_ui.assert_called_once_with(main_backend_client.return_value, main_settings, main_charts_dir)
    main_asgi_transport.assert_not_called()


@pytest.mark.usefixtures("main_charts_dir", "main_build_ui")
def test_without_a_backend_url_the_ui_talks_to_the_api_in_the_same_process(
    main_api: FastAPI,
    main_backend_client: MagicMock,
    main_asgi_transport: MagicMock,
    main_in_process_settings: FrontendSettings,
) -> None:
    main.create_app()

    main_backend_client.assert_called_once_with(
        main.IN_PROCESS_BACKEND_URL, main_in_process_settings.request_timeout_s, http_client_of(main_backend_client)
    )
    main_asgi_transport.assert_called_once_with(app=main_api)


@pytest.mark.usefixtures("main_charts_dir", "main_build_ui", "main_in_process_settings", "main_api")
async def test_in_process_client_reaches_the_api_without_a_network(main_backend_client: MagicMock) -> None:
    main.create_app()

    response = await http_client_of(main_backend_client).get(f"{main.IN_PROCESS_BACKEND_URL}/api/health")

    assert response.status_code == 200


@pytest.mark.usefixtures("main_charts_dir", "main_build_ui", "main_settings", "main_api")
def test_the_http_client_stays_open_while_the_app_runs(main_backend_client: MagicMock) -> None:
    with TestClient(main.create_app()):  # `with` runs the lifespans
        assert not http_client_of(main_backend_client).is_closed


@pytest.mark.usefixtures("main_charts_dir", "main_build_ui", "main_settings", "main_api")
def test_the_http_client_is_closed_when_the_app_shuts_down(main_backend_client: MagicMock) -> None:
    with TestClient(main.create_app()):
        pass

    assert http_client_of(main_backend_client).is_closed


def test_module_exposes_an_asgi_app() -> None:
    assert isinstance(main.app, FastAPI)
