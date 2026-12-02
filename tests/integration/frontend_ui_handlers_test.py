"""The page callbacks with the real handlers and client (in-memory HTTP stub behind them)."""

import re
from pathlib import Path
from typing import Any

import gradio as gr
import httpx
import pytest

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.assets import SAMPLE_CSV
from llm_data_analyst.frontend.ui import ask_for_ui, build_ui, load_for_ui, no_change, reset_dataset, restore_for_ui
from tests.integration.conftest import API_KEY, ClientMaker
from tests.shared.factories.api import AnswerResponseFactory, DatasetResponseFactory, ErrorResponseFactory
from tests.shared.factories.config import FrontendSettingsFactory

MAX_BYTES = 5_000_000
QUESTION = "How many rows?"


async def test_load_for_ui_returns_the_page_values_for_the_sample(make_client: ClientMaker) -> None:
    body = DatasetResponseFactory.build(dataset_id="ds7", rows=200)
    client = make_client(lambda request: httpx.Response(200, json=body))

    dataset_id, conversation, chat, chatbot, summary, table = await load_for_ui(str(SAMPLE_CSV), client, MAX_BYTES)

    assert (dataset_id, conversation, chat, chatbot) == ("ds7", [], [], [])
    assert "200 rows" in summary["value"]
    assert table["value"]["headers"] == [c["name"] for c in body["columns"]]


async def test_restore_for_ui_returns_the_page_values_for_a_stored_dataset(make_client: ClientMaker) -> None:
    body = DatasetResponseFactory.build(dataset_id="ds7", rows=200)
    client = make_client(lambda request: httpx.Response(200, json=body))

    dataset_id, _, _, _, summary, _ = await restore_for_ui("ds7", client)

    assert dataset_id == "ds7"
    assert "200 rows" in summary["value"]


async def test_restore_for_ui_of_an_expired_dataset_warns_and_resets(make_client: ClientMaker) -> None:
    body = ErrorResponseFactory.build(code="dataset_not_found")
    client = make_client(lambda request: httpx.Response(404, json=body))

    with pytest.warns(UserWarning, match=re.escape(texts.MSG_DATASET_EXPIRED)):
        values = await restore_for_ui("ds1", client)

    assert values == reset_dataset()


async def test_ask_for_ui_returns_the_new_chat_and_clears_the_question(
    make_client: ClientMaker, tmp_path: Path
) -> None:
    body = AnswerResponseFactory.build(answer="Done.", charts=[AnswerResponseFactory.chart()])
    client = make_client(lambda request: httpx.Response(200, json=body))

    question, dataset_id, conversation, chat, chatbot, _, _ = await ask_for_ui(
        QUESTION, API_KEY, "ds1", [], [], client, tmp_path
    )

    assert (question, dataset_id) == ("", "ds1")
    assert conversation[-1] == {"role": "assistant", "content": "Done."}
    assert len(chatbot) == len(chat)
    assert chat[-1].image_path is not None


async def test_a_backend_error_becomes_a_warning_with_the_mapped_text(make_client: ClientMaker, tmp_path: Path) -> None:
    body = ErrorResponseFactory.build(code="invalid_api_key")
    client = make_client(lambda request: httpx.Response(401, json=body))

    with pytest.warns(UserWarning, match=re.escape(texts.MSG_CHECK_KEY)):
        values = await ask_for_ui(QUESTION, API_KEY, "ds1", [], [], client, tmp_path)

    assert values == no_change(7)


async def test_an_expired_dataset_returns_the_reset_values(make_client: ClientMaker, tmp_path: Path) -> None:
    body = ErrorResponseFactory.build(code="dataset_not_found")
    client = make_client(lambda request: httpx.Response(404, json=body))

    with pytest.warns(UserWarning, match=texts.MSG_DATASET_EXPIRED):
        result = await ask_for_ui(QUESTION, API_KEY, "ds1", [], [], client, tmp_path)

    assert result[:5] == (QUESTION, None, [], [], [])


def _callback(demo: gr.Blocks, api_name: str) -> Any:
    (fn,) = [f.fn for f in demo.fns.values() if f.api_name == api_name]
    return fn


async def test_a_load_error_becomes_a_warning(make_client: ClientMaker, tmp_path: Path) -> None:
    client = make_client(lambda request: httpx.Response(200, json={}))
    not_csv = tmp_path / "data.txt"

    with pytest.warns(UserWarning, match=re.escape(texts.MSG_NOT_CSV)):
        values = await load_for_ui(str(not_csv), client, MAX_BYTES)

    assert values == no_change(6)


async def test_the_page_callbacks_reach_the_backend_through_the_real_handlers(
    make_client: ClientMaker, tmp_path: Path
) -> None:
    def backend(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=DatasetResponseFactory.build(dataset_id="ds9"))
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json=AnswerResponseFactory.build(answer="Done."))
        return httpx.Response(200, json=DatasetResponseFactory.build(dataset_id="ds9"))

    demo = build_ui(make_client(backend), FrontendSettingsFactory.build(), tmp_path)

    sample = await _callback(demo, "load_sample")()
    uploaded = await _callback(demo, "load_dataset")(str(SAMPLE_CSV))
    restored = await _callback(demo, "restore_dataset")("ds9")
    asked = await _callback(demo, "ask")(QUESTION, API_KEY, "ds9", [], [])

    assert sample[0] == uploaded[0] == restored[0] == "ds9"
    assert asked[2][-1] == {"role": "assistant", "content": "Done."}
