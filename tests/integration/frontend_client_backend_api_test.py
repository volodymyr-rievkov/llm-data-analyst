"""Real frontend client talking to the real backend app in-process, with a fake Groq server behind it."""

import json

import pytest

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.assets import SAMPLE_CSV
from llm_data_analyst.frontend.client import BackendClient
from llm_data_analyst.frontend.errors import DatasetExpiredError, RequestFailedError
from llm_data_analyst.frontend.models import Message
from tests.integration.conftest import API_KEY, FakeGroq
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.groq import GroqReplyFactory
from tests.shared.png import PNG_SIGNATURE

SAMPLE_KINDS = {
    "order_id": "number",
    "date": "date",
    "city": "text",
    "category": "text",
    "product": "text",
    "quantity": "number",
    "unit_price": "number",
    "discount": "number",
    "payment": "text",
    "returned": "boolean",
}
QUESTION: list[Message] = [{"role": "user", "content": "How many orders per city, and a chart?"}]
AGGREGATE = ("aggregate", {"group_by": ["city"], "agg": "count"})
CHART = ("make_chart", {"kind": "bar", "x": "city", "y": "quantity", "agg": "sum"})


async def _upload_sample(client: BackendClient) -> str:
    info = await client.upload_dataset(SAMPLE_CSV.name, SAMPLE_CSV.read_bytes())
    return info.dataset_id


async def test_upload_of_the_sample_returns_rows_and_column_kinds(backend_client: BackendClient) -> None:
    info = await backend_client.upload_dataset(SAMPLE_CSV.name, SAMPLE_CSV.read_bytes())

    assert info.rows == 200
    assert {c.name: c.kind for c in info.columns} == SAMPLE_KINDS


async def test_a_stored_dataset_can_be_read_again_with_the_same_summary(backend_client: BackendClient) -> None:
    uploaded = await backend_client.upload_dataset(SAMPLE_CSV.name, SAMPLE_CSV.read_bytes())

    restored = await backend_client.get_dataset(uploaded.dataset_id)

    assert restored.dataset_id == uploaded.dataset_id
    assert restored.rows == 200
    assert {c.name: c.kind for c in restored.columns} == SAMPLE_KINDS
    assert restored.preview == uploaded.preview


async def test_reading_an_unknown_dataset_means_the_session_expired(backend_client: BackendClient) -> None:
    with pytest.raises(DatasetExpiredError):
        await backend_client.get_dataset("unknown-id")


async def test_ask_returns_the_steps_the_chart_and_the_answer(
    backend_client: BackendClient, fake_groq: FakeGroq
) -> None:
    fake_groq.reply(
        GroqReplyFactory.tool_calls([AGGREGATE]),
        GroqReplyFactory.tool_calls([CHART]),
        GroqReplyFactory.content("Done."),
    )
    dataset_id = await _upload_sample(backend_client)

    answer = await backend_client.ask(dataset_id, QUESTION, API_KEY)

    assert [s.tool for s in answer.steps] == ["aggregate", "make_chart"]
    assert not any(s.is_error for s in answer.steps)
    (chart,) = answer.charts
    assert chart.png.startswith(PNG_SIGNATURE)
    assert answer.answer == "Done."


async def test_the_key_reaches_groq_only_in_the_authorization_header(
    backend_client: BackendClient, fake_groq: FakeGroq
) -> None:
    fake_groq.reply(GroqReplyFactory.content("Done."))
    dataset_id = await _upload_sample(backend_client)

    await backend_client.ask(dataset_id, QUESTION, API_KEY)

    assert fake_groq.requests
    for request in fake_groq.requests:
        assert request.headers["Authorization"] == f"Bearer {API_KEY}"
        others = {name: value for name, value in request.headers.items() if name != "Authorization"}
        assert API_KEY not in json.dumps(others)
        assert API_KEY not in json.dumps(request.body)


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, texts.MSG_CHECK_KEY), (429, texts.MSG_RATE_LIMITED)],
)
async def test_a_groq_failure_reaches_the_user_as_a_friendly_message(
    backend_client: BackendClient, fake_groq: FakeGroq, status: int, message: str
) -> None:
    fake_groq.reply(status)
    dataset_id = await _upload_sample(backend_client)

    with pytest.raises(RequestFailedError) as caught:
        await backend_client.ask(dataset_id, QUESTION, API_KEY)

    assert caught.value.message == message


async def test_an_unknown_dataset_id_means_the_session_expired(backend_client: BackendClient) -> None:
    with pytest.raises(DatasetExpiredError):
        await backend_client.ask("unknown-id", QUESTION, API_KEY)


async def test_a_too_long_message_is_rejected_before_groq(backend_client: BackendClient, fake_groq: FakeGroq) -> None:
    dataset_id = await _upload_sample(backend_client)
    too_long: list[Message] = [{"role": "user", "content": "x" * (SettingsFactory.build().max_message_chars + 1)}]

    with pytest.raises(RequestFailedError) as caught:
        await backend_client.ask(dataset_id, too_long, API_KEY)

    assert caught.value.message == texts.MSG_TOO_LONG
    assert fake_groq.requests == []
