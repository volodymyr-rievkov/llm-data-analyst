from collections.abc import Awaitable, Callable, MutableMapping
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import gradio as gr
import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

from llm_data_analyst import main
from llm_data_analyst.frontend.config import FrontendSettings
from llm_data_analyst.frontend.ui import PAGE_CSS


def http_client_of(backend_client: MagicMock) -> httpx.AsyncClient:
    http = backend_client.call_args.args[2]
    assert isinstance(http, httpx.AsyncClient)
    return http


@pytest.mark.usefixtures("main_charts_dir", "main_settings", "main_build_ui")
def test_create_app_serves_the_api_and_mounts_the_ui_at_the_root(mocker: MockerFixture, main_api: FastAPI) -> None:
    mount = mocker.patch.object(gr, "mount_gradio_app", wraps=gr.mount_gradio_app)

    app = main.create_app()

    mount.assert_called_once_with(main_api, main.build_ui.return_value, path="/", css=PAGE_CSS)  # type: ignore[attr-defined]
    assert {"/api/health", "/api/v1/datasets"} <= set(app.openapi()["paths"])


@pytest.mark.usefixtures("main_charts_dir", "main_settings", "main_api")
def test_create_app_gives_the_page_its_css(main_build_ui: MagicMock) -> None:
    main.create_app()

    assert main_build_ui.return_value.css == PAGE_CSS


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


HTML = "<!doctype html><html><head><title>Ünï</title></head><body>page</body></html>"
HTML_TYPE = "text/html; charset=utf-8"
Message = dict[str, Any]


def raw_response(
    body_chunks: list[bytes], status: int = 200, content_type: str = HTML_TYPE, encoding: str | None = None
) -> Callable[[Any, Any, Any], Awaitable[None]]:
    """A hand-written ASGI app that sends its body in the given chunks."""

    async def app(scope: Any, receive: Any, send: Any) -> None:
        headers = [(b"content-type", content_type.encode()), (b"content-length", b"999"), (b"x-kept", b"yes")]
        if encoding is not None:
            headers.append((b"content-encoding", encoding.encode()))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        for index, chunk in enumerate(body_chunks):
            await send({"type": "http.response.body", "body": chunk, "more_body": index < len(body_chunks) - 1})

    return app


async def sent_by(app: Any, scope: Message) -> list[Message]:
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request"}

    async def send(message: Message) -> None:
        sent.append(message)

    await app(scope, receive, send)
    return sent


def page_scope(method: str = "GET", path: str = main.PAGE_PATH) -> Message:
    return {"type": "http", "method": method, "path": path, "headers": []}


def english_app() -> FastAPI:
    app = FastAPI()

    @app.get("/")
    def page() -> HTMLResponse:
        return HTMLResponse(HTML)

    @app.post("/")
    def posted() -> HTMLResponse:
        return HTMLResponse(HTML)

    @app.get("/other")
    def other() -> HTMLResponse:
        return HTMLResponse(HTML)

    @app.get("/missing-page")
    def missing() -> Response:
        return HTMLResponse(HTML, status_code=404)

    app.add_middleware(main.EnglishPageMiddleware)
    return app


def test_force_english_inserts_the_script_right_after_the_head_tag() -> None:
    assert main.force_english(HTML) == HTML.replace("<head>", f"<head>{main.ENGLISH_LOCALE_SCRIPT}", 1)


def test_force_english_touches_only_the_first_head_tag() -> None:
    twice = "<head><head>"

    assert main.force_english(twice).count(main.ENGLISH_LOCALE_SCRIPT) == 1
    assert main.force_english(twice) == f"<head>{main.ENGLISH_LOCALE_SCRIPT}<head>"


def test_force_english_leaves_html_without_a_head_tag_unchanged() -> None:
    assert main.force_english("<html><body>x</body></html>") == "<html><body>x</body></html>"


def test_the_locale_script_sets_the_language_to_english() -> None:
    assert "navigator, 'language'" in main.ENGLISH_LOCALE_SCRIPT
    assert "navigator, 'languages'" in main.ENGLISH_LOCALE_SCRIPT
    assert main.ENGLISH_LOCALE_SCRIPT.startswith("<script>")
    assert main.ENGLISH_LOCALE_SCRIPT.endswith("</script>")


def test_the_page_gets_the_script_and_a_matching_content_length() -> None:
    with TestClient(english_app()) as client:
        response = client.get("/")

    expected = main.force_english(HTML)
    assert response.text == expected
    assert response.headers["content-length"] == str(len(expected.encode()))
    assert response.headers["content-type"] == HTML_TYPE


async def test_a_body_sent_in_several_chunks_is_joined_and_rewritten() -> None:
    encoded = HTML.encode()
    cut = encoded.index("Ü".encode()) + 1  # inside a two-byte character
    app = main.EnglishPageMiddleware(raw_response([encoded[:cut], encoded[cut:]]))

    start, body = await sent_by(app, page_scope())

    expected = main.force_english(HTML).encode()
    assert body == {"type": "http.response.body", "body": expected}
    assert (b"content-length", str(len(expected)).encode()) in start["headers"]
    assert [value for name, value in start["headers"] if name == b"content-length"] == [str(len(expected)).encode()]
    assert (b"x-kept", b"yes") in start["headers"]
    assert start["status"] == 200


@pytest.mark.parametrize(
    ("scope", "response"),
    [
        (page_scope(path="/other"), raw_response([HTML.encode()])),
        (page_scope(method="POST"), raw_response([HTML.encode()])),
        (page_scope(), raw_response([HTML.encode()], status=404)),
        (page_scope(), raw_response([b"{}"], content_type="application/json")),
        (page_scope(), raw_response([HTML.encode()], encoding="gzip")),
    ],
    ids=["other path", "other method", "not 200", "not html", "content-encoding"],
)
async def test_every_other_response_is_passed_on_unchanged(scope: Message, response: Any) -> None:
    through = await sent_by(main.EnglishPageMiddleware(response), scope)
    direct = await sent_by(response, scope)

    assert through == direct


def test_other_paths_methods_and_statuses_through_a_real_app_are_unchanged() -> None:
    with TestClient(english_app()) as client:
        other = client.get("/other")
        posted = client.post("/")
        missing = client.get("/missing-page")

    assert other.text == posted.text == missing.text == HTML


async def test_a_non_http_scope_goes_straight_to_the_inner_app() -> None:
    seen: list[tuple[Any, Any, Any]] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        seen.append((scope, receive, send))

    middleware = main.EnglishPageMiddleware(inner)
    scope = {"type": "lifespan"}

    async def receive() -> Message:
        return {"type": "lifespan.startup"}

    async def send(message: MutableMapping[str, Any]) -> None:
        return None

    await middleware(scope, receive, send)

    assert seen == [(scope, receive, send)]


@pytest.mark.usefixtures("main_charts_dir", "main_build_ui", "main_settings")
def test_create_app_adds_the_english_page_middleware(mocker: MockerFixture, main_api: FastAPI) -> None:
    add = mocker.spy(main_api, "add_middleware")

    main.create_app()

    add.assert_called_once_with(main.EnglishPageMiddleware)
