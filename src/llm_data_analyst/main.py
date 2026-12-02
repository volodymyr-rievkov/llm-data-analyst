"""One ASGI app: the API under /api and the Gradio page at /. Run: `uvicorn llm_data_analyst.main:app`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from http import HTTPStatus
from typing import Any

import gradio as gr
import httpx
from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from llm_data_analyst.backend.api.app import create_api
from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.frontend.config import charts_dir, get_frontend_settings
from llm_data_analyst.frontend.ui import PAGE_CSS, build_ui

# Placeholder host for in-process calls; the ASGI transport ignores it.
IN_PROCESS_BACKEND_URL = "http://in-process"
PAGE_PATH = "/"
HEAD_TAG = "<head>"
ENGLISH_LOCALE_SCRIPT = (
    "<script>"
    "Object.defineProperty(navigator, 'language', {get: () => 'en'});"
    "Object.defineProperty(navigator, 'languages', {get: () => ['en']});"
    "</script>"
)


def force_english(html: str) -> str:
    """Inserts ENGLISH_LOCALE_SCRIPT right after the first HEAD_TAG; unchanged if there is none."""
    return html.replace(HEAD_TAG, HEAD_TAG + ENGLISH_LOCALE_SCRIPT, 1)


def _is_page_html(start: Message) -> bool:
    headers = Headers(raw=start["headers"])
    return (
        start["status"] == HTTPStatus.OK
        and headers.get("content-type", "").startswith("text/html")
        and "content-encoding" not in headers
    )


class _PageRewriter:
    """Wraps `send`: holds back an HTML page response, rewrites it, and passes everything else on."""

    def __init__(self, send: Send) -> None:
        self._send = send
        self._start: Message | None = None
        self._body = b""

    async def __call__(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            if _is_page_html(message):
                self._start = message
            else:
                await self._send(message)
        elif self._start is None:
            await self._send(message)
        else:
            self._body += message.get("body", b"")
            if not message.get("more_body", False):
                await self._flush(self._start)

    async def _flush(self, start: Message) -> None:
        body = force_english(self._body.decode()).encode()
        headers = [(name, value) for name, value in start["headers"] if name.lower() != b"content-length"]
        headers.append((b"content-length", str(len(body)).encode()))
        await self._send({**start, "headers": headers})
        await self._send({"type": "http.response.body", "body": body})


class EnglishPageMiddleware:
    """Pure ASGI middleware: adds ENGLISH_LOCALE_SCRIPT to the page HTML. See specs/frontend/SPEC.md."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        is_page = scope["type"] == "http" and scope["method"] == "GET" and scope["path"] == PAGE_PATH
        await self.app(scope, receive, _PageRewriter(send) if is_page else send)


def _close_on_shutdown(app: FastAPI, http: httpx.AsyncClient) -> None:
    """Close `http` when the app's lifespan ends."""
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(scope: FastAPI) -> AsyncIterator[Any]:
        try:
            async with inner(scope) as state:
                yield state
        finally:
            await http.aclose()

    app.router.lifespan_context = lifespan


def create_app() -> FastAPI:
    settings = get_frontend_settings()
    api = create_api()
    if settings.backend_url is None:
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=api))
        backend_url = IN_PROCESS_BACKEND_URL
    else:
        http = httpx.AsyncClient()
        backend_url = settings.backend_url
    _close_on_shutdown(api, http)
    client = BackendClient(backend_url, settings.request_timeout_s, http)
    api.add_middleware(EnglishPageMiddleware)
    mounted: FastAPI = gr.mount_gradio_app(api, build_ui(client, settings, charts_dir()), path="/", css=PAGE_CSS)
    return mounted


app = create_app()
