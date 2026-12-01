"""Real app (lifespan, deps, routes), real agent loop and real GroqClient, with a fake Groq HTTP server."""

import base64
import json
from collections.abc import Callable, Iterator

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from werkzeug import Request, Response

from llm_data_analyst.backend.api.app import create_api
from llm_data_analyst.backend.api.deps import get_settings
from llm_data_analyst.backend.delimiters import ANSWER_CLOSE, ANSWER_OPEN, QUESTION_CLOSE, QUESTION_OPEN
from tests.integration.conftest import FakeGroq
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.frames import CsvFactory
from tests.shared.factories.groq import GroqReplyFactory
from tests.shared.png import PNG_SIGNATURE

API_KEY = "gsk_integration_secret"
KEY_HEADER = {"X-Groq-Api-Key": API_KEY}
QUESTION = {"messages": [{"role": "user", "content": "Total quantity per region, and a chart?"}]}
TOTALS = ("aggregate", {"group_by": ["Регіон"], "metric": "Кількість"})
CHART = ("make_chart", {"kind": "bar", "x": "Регіон", "y": "Кількість"})


@pytest.fixture
def app(fake_groq: FakeGroq) -> FastAPI:
    app = create_api()
    settings = SettingsFactory.build(groq_base_url=fake_groq.base_url, llm_timeout_s=0.5, agent_timeout_s=10.0)
    app.dependency_overrides[get_settings] = lambda: settings
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:  # `with` runs the lifespan that creates the store and HTTP client
        yield test_client


def _upload(client: TestClient) -> str:
    response = client.post("/api/v1/datasets", files={"file": ("sales.csv", CsvFactory.ukrainian_sales(), "text/csv")})
    assert response.status_code == 200
    dataset_id: str = response.json()["dataset_id"]
    return dataset_id


def _ask(client: TestClient, dataset_id: str) -> httpx2.Response:
    return client.post(f"/api/v1/datasets/{dataset_id}/messages", json=QUESTION, headers=KEY_HEADER)


def test_upload_then_ask_runs_the_tools_and_returns_answer_steps_and_chart(
    client: TestClient, fake_groq: FakeGroq
) -> None:
    fake_groq.reply(GroqReplyFactory.tool_calls([TOTALS, CHART]), GroqReplyFactory.content("Львів leads with 30."))
    dataset_id = _upload(client)

    response = _ask(client, dataset_id)

    body = response.json()
    assert response.status_code == 200
    assert body["answer"] == "Львів leads with 30."
    assert [(s["tool"], s["is_error"]) for s in body["steps"]] == [("aggregate", False), ("make_chart", False)]
    assert [c["id"] for c in body["charts"]] == [1]
    assert base64.b64decode(body["charts"][0]["png_base64"]).startswith(PNG_SIGNATURE)


def test_language_check_answer_is_returned_and_its_request_has_no_tools(
    app: FastAPI, client: TestClient, fake_groq: FakeGroq
) -> None:
    app.dependency_overrides[get_settings] = lambda: SettingsFactory.build(
        groq_base_url=fake_groq.base_url, llm_timeout_s=0.5, agent_timeout_s=10.0, answer_language_check=True
    )
    fake_groq.reply(
        GroqReplyFactory.tool_calls([TOTALS, CHART]),
        GroqReplyFactory.content("Lviv leads with 30 units."),
        GroqReplyFactory.content("Lviv is first with 30 units."),
    )
    dataset_id = _upload(client)

    response = _ask(client, dataset_id)

    assert response.status_code == 200
    assert response.json()["answer"] == "Lviv is first with 30 units."
    *_, check = (r.body for r in fake_groq.requests)
    assert len(fake_groq.requests) == 3
    assert "tools" not in check
    assert "tool_choice" not in check
    user = check["messages"][-1]["content"]
    asked = QUESTION["messages"][0]["content"]
    assert (
        user == f"{QUESTION_OPEN}\n{asked}\n{QUESTION_CLOSE}\n{ANSWER_OPEN}\nLviv leads with 30 units.\n{ANSWER_CLOSE}"
    )


def test_tool_results_go_back_to_groq_in_the_second_request(client: TestClient, fake_groq: FakeGroq) -> None:
    fake_groq.reply(GroqReplyFactory.tool_calls([TOTALS, CHART]), GroqReplyFactory.content("done"))
    dataset_id = _upload(client)

    _ask(client, dataset_id)

    first, second = (r.body for r in fake_groq.requests)
    assert [m["role"] for m in first["messages"]] == ["system", "user"]
    assistant, *tool_messages = second["messages"][2:]
    assert assistant["role"] == "assistant"
    assert assistant["content"] is None
    assert "reasoning" not in assistant
    assert [c["id"] for c in assistant["tool_calls"]] == ["call_0", "call_1"]
    assert [(m["role"], m["tool_call_id"], m["name"]) for m in tool_messages] == [
        ("tool", "call_0", "aggregate"),
        ("tool", "call_1", "make_chart"),
    ]
    assert "Львів,30" in tool_messages[0]["content"].splitlines()


def test_key_arrives_only_in_the_authorization_header(app: FastAPI, client: TestClient, fake_groq: FakeGroq) -> None:
    fake_groq.reply(GroqReplyFactory.tool_calls([TOTALS]), GroqReplyFactory.content("done"))
    dataset_id = _upload(client)

    response = _ask(client, dataset_id)

    assert API_KEY not in response.text
    for received in fake_groq.requests:
        assert received.headers["Authorization"] == f"Bearer {API_KEY}"
        assert API_KEY not in json.dumps(received.body)
        assert [v for k, v in received.headers.items() if k != "Authorization" and API_KEY in v] == []
    assert API_KEY not in repr(vars(app.state))
    assert "Authorization" not in app.state.http_client.headers


@pytest.mark.parametrize(
    ("groq_status", "status", "code"),
    [(401, 401, "invalid_api_key"), (429, 429, "rate_limited"), (500, 502, "provider_error")],
)
def test_groq_failure_becomes_an_api_error(
    client: TestClient, fake_groq: FakeGroq, groq_status: int, status: int, code: str
) -> None:
    fake_groq.reply(groq_status)
    dataset_id = _upload(client)

    response = _ask(client, dataset_id)

    assert response.status_code == status
    assert response.json()["code"] == code
    assert API_KEY not in response.text


def test_tool_use_failed_is_retried_and_answered(client: TestClient, fake_groq: FakeGroq) -> None:
    broken = GroqReplyFactory.error("tool_use_failed", "bad call")
    fake_groq.reply(lambda _: _json_response(400, broken), GroqReplyFactory.content("recovered"))
    dataset_id = _upload(client)

    response = _ask(client, dataset_id)

    assert response.json()["answer"] == "recovered"
    assert len(fake_groq.requests) == 2


def test_long_earlier_assistant_message_does_not_fail_the_ask(client: TestClient, fake_groq: FakeGroq) -> None:
    cap = SettingsFactory.build().max_message_chars
    fake_groq.reply(GroqReplyFactory.content("fine"))
    dataset_id = _upload(client)
    messages = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "x" * (cap + 500)},
        {"role": "user", "content": "next question"},
    ]

    response = client.post(f"/api/v1/datasets/{dataset_id}/messages", json={"messages": messages}, headers=KEY_HEADER)

    assert response.status_code == 200
    assert response.json()["answer"] == "fine"
    sent = fake_groq.requests[0].body["messages"]
    assert [m["content"] for m in sent[1:]] == ["first", "x" * cap, "next question"]


def test_rate_limit_with_a_wait_longer_than_the_retry_limit_sets_retry_after(
    client: TestClient, fake_groq: FakeGroq
) -> None:
    too_long = str(SettingsFactory.build().rate_limit_retry_max_s + 5)
    fake_groq.reply(lambda _: Response("{}", status=429, headers={"Retry-After": too_long}))
    dataset_id = _upload(client)

    response = _ask(client, dataset_id)

    assert response.status_code == 429
    assert response.headers["retry-after"] == too_long.removesuffix(".0")
    assert len(fake_groq.requests) == 1


def test_missing_key_never_reaches_groq(client: TestClient, fake_groq: FakeGroq) -> None:
    dataset_id = _upload(client)

    response = client.post(f"/api/v1/datasets/{dataset_id}/messages", json=QUESTION)

    assert response.status_code == 401
    assert response.json()["code"] == "missing_api_key"
    assert fake_groq.requests == []


def test_unknown_dataset_never_reaches_groq(client: TestClient, fake_groq: FakeGroq) -> None:
    response = _ask(client, "missing")

    assert response.status_code == 404
    assert fake_groq.requests == []


def test_slow_groq_reply_becomes_provider_timeout(
    client: TestClient, fake_groq: FakeGroq, slow_reply: Callable[[Request], Response]
) -> None:
    fake_groq.reply(slow_reply)
    dataset_id = _upload(client)

    response = _ask(client, dataset_id)

    assert response.status_code == 504
    assert response.json()["code"] == "provider_timeout"


def test_non_ascii_key_never_reaches_groq(client: TestClient, fake_groq: FakeGroq) -> None:
    dataset_id = _upload(client)

    headers = {b"X-Groq-Api-Key": "kéy".encode("latin-1")}

    response = client.post(f"/api/v1/datasets/{dataset_id}/messages", json=QUESTION, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_api_key"
    assert fake_groq.requests == []


def test_conversation_ending_with_the_assistant_never_reaches_groq(client: TestClient, fake_groq: FakeGroq) -> None:
    dataset_id = _upload(client)
    body = {"messages": [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}]}

    response = client.post(f"/api/v1/datasets/{dataset_id}/messages", json=body, headers=KEY_HEADER)

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_messages"
    assert fake_groq.requests == []


def test_malformed_json_body_is_invalid_request(client: TestClient) -> None:
    dataset_id = _upload(client)

    response = client.post(
        f"/api/v1/datasets/{dataset_id}/messages", content=b"{oops", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_upload_over_the_limit_is_rejected_by_the_real_store_path(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_settings] = lambda: SettingsFactory.build(max_upload_bytes=10)

    response = client.post("/api/v1/datasets", files={"file": ("sales.csv", CsvFactory.ukrainian_sales())})

    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"


def test_health_and_routing_errors_use_the_error_body(client: TestClient) -> None:
    missing = client.get("/api/nope")
    wrong_method = client.get("/api/v1/datasets")

    assert client.get("/api/health").json() == {"status": "ok"}
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    assert (wrong_method.status_code, wrong_method.json()["code"]) == (405, "method_not_allowed")
    assert "POST" in wrong_method.headers["allow"]


def _json_response(status: int, body: dict[str, object]) -> Response:
    return Response(json.dumps(body), status=status, content_type="application/json")
