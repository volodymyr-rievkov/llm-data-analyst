import base64
from typing import Any

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

from llm_data_analyst.backend.api.deps import get_settings
from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.data.summary import describe_dataset
from llm_data_analyst.backend.domain import errors
from llm_data_analyst.backend.domain.models import AgentResult, ChatMessage, StepRecord
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.frames import CsvFactory, DataFrameFactory
from tests.shared.scripted_llm import ScriptedLLM
from tests.unit.backend.api.conftest import API_KEY

UPLOAD_URL = "/api/v1/datasets"
KEY_HEADER = {"X-Groq-Api-Key": API_KEY}
LEAKY_TEXT = "secret-user-text"
USER_BODY = {"messages": [{"role": "user", "content": "How many rows?"}]}

# Mirrors the error table in specs/agent-api/SPEC.md (errors the agent can raise).
AGENT_ERRORS = [
    (errors.InvalidApiKeyError, 401, "invalid_api_key"),
    (errors.RateLimitedError, 429, "rate_limited"),
    (errors.ProviderError, 502, "provider_error"),
    (errors.ProviderTimeoutError, 504, "provider_timeout"),
    (errors.AgentTimeoutError, 504, "agent_timeout"),
]


def _messages_url(dataset_id: str) -> str:
    return f"/api/v1/datasets/{dataset_id}/messages"


def _dataset_url(dataset_id: str) -> str:
    return f"{UPLOAD_URL}/{dataset_id}"


@pytest.fixture
def dataset_id(store: DatasetStore) -> str:
    return store.add(DataFrameFactory.build())


def test_health_needs_no_key(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_upload_stores_the_frame_and_describes_it(client: TestClient, store: DatasetStore) -> None:
    response = client.post(UPLOAD_URL, files={"file": ("data.csv", CsvFactory.build(), "text/csv")})

    body = response.json()
    assert response.status_code == 200
    assert body["rows"] == 3
    assert body["columns"] == [
        {"name": "name", "kind": "text"},
        {"name": "age", "kind": "number"},
        {"name": "city", "kind": "text"},
    ]
    assert body["preview"][0] == {"name": "Anna", "age": 31, "city": "Lviv"}
    assert list(store.get(body["dataset_id"]).columns) == ["name", "age", "city"]


def test_upload_reads_a_cp1251_semicolon_file(client: TestClient) -> None:
    response = client.post(UPLOAD_URL, files={"file": ("sales.csv", CsvFactory.ukrainian_sales())})

    body = response.json()
    assert response.status_code == 200
    assert body["rows"] == 12
    assert body["columns"][0] == {"name": "Регіон", "kind": "text"}


def test_upload_needs_no_key(client: TestClient) -> None:
    response = client.post(UPLOAD_URL, files={"file": ("data.csv", CsvFactory.build())})

    assert response.status_code == 200


def test_upload_over_the_limit_is_413(api: FastAPI, client: TestClient) -> None:
    small = SettingsFactory.build(max_upload_bytes=10)
    api.dependency_overrides[get_settings] = lambda: small

    response = client.post(UPLOAD_URL, files={"file": ("data.csv", CsvFactory.build())})

    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"


def test_upload_reads_at_most_one_byte_past_the_limit(api: FastAPI, client: TestClient, mocker: MockerFixture) -> None:
    small = SettingsFactory.build(max_upload_bytes=10)
    api.dependency_overrides[get_settings] = lambda: small
    read = mocker.patch("starlette.datastructures.UploadFile.read", return_value=b"x" * 11)

    client.post(UPLOAD_URL, files={"file": ("data.csv", b"x")})

    read.assert_awaited_once_with(11)


def test_upload_without_file_field_is_invalid_request(client: TestClient) -> None:
    response = client.post(UPLOAD_URL, data={"other": "x"})

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_upload_of_an_empty_file_is_invalid_csv(client: TestClient) -> None:
    response = client.post(UPLOAD_URL, files={"file": ("data.csv", b"")})

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_csv"


def test_get_dataset_describes_the_stored_frame(client: TestClient, dataset_id: str) -> None:
    info = describe_dataset(DataFrameFactory.build())

    response = client.get(_dataset_url(dataset_id))

    assert response.status_code == 200
    assert response.json() == {
        "dataset_id": dataset_id,
        "rows": info.rows,
        "columns": [{"name": c.name, "kind": c.kind} for c in info.columns],
        "preview": info.preview,
    }


def test_get_dataset_has_the_shape_of_the_upload(client: TestClient) -> None:
    upload = client.post(UPLOAD_URL, files={"file": ("data.csv", CsvFactory.build(), "text/csv")})

    response = client.get(_dataset_url(upload.json()["dataset_id"]))

    assert response.status_code == 200
    assert response.json() == upload.json()


def test_get_dataset_needs_no_key(client: TestClient, dataset_id: str) -> None:
    response = client.get(_dataset_url(dataset_id))

    assert "x-groq-api-key" not in response.request.headers
    assert response.status_code == 200


def test_get_unknown_dataset_is_404(client: TestClient) -> None:
    response = client.get(_dataset_url("nope"))

    assert response.status_code == 404
    assert response.json()["code"] == "dataset_not_found"


def test_get_dataset_goes_through_the_store(
    client: TestClient, store: DatasetStore, dataset_id: str, mocker: MockerFixture
) -> None:
    spy = mocker.spy(store, "get")

    client.get(_dataset_url(dataset_id))

    spy.assert_called_once_with(dataset_id)


def test_delete_on_a_dataset_is_405(client: TestClient, dataset_id: str) -> None:
    response = client.delete(_dataset_url(dataset_id))

    assert response.status_code == 405
    assert response.json()["code"] == "method_not_allowed"


def test_answer_has_text_steps_and_base64_charts(client: TestClient, dataset_id: str, result: AgentResult) -> None:
    response = client.post(_messages_url(dataset_id), json=USER_BODY, headers=KEY_HEADER)

    step, chart = result.steps[0], result.charts[0]
    assert response.status_code == 200
    assert response.json() == {
        "answer": result.answer,
        "steps": [{"tool": step.tool, "args": step.args, "summary": step.summary, "is_error": step.is_error}],
        "charts": [{"id": chart.id, "title": chart.title, "png_base64": base64.b64encode(chart.png).decode("ascii")}],
    }


def test_failed_steps_are_reported(client: TestClient, dataset_id: str, agent: Any) -> None:
    agent.return_value = AgentResult("answer", [StepRecord("t", {}, "bad", is_error=True)], [])

    response = client.post(_messages_url(dataset_id), json=USER_BODY, headers=KEY_HEADER)

    assert response.json()["steps"][0]["is_error"] is True


def test_agent_gets_key_frame_cleaned_conversation_and_settings(
    client: TestClient, dataset_id: str, agent: Any, llm: ScriptedLLM, settings: Settings
) -> None:
    body = {"messages": [{"role": "user", "content": "  hi  "}]}

    client.post(_messages_url(dataset_id), json=body, headers={"X-Groq-Api-Key": f"  {API_KEY} "})

    agent.assert_awaited_once()
    passed_llm, key, df, conversation, passed_settings = agent.await_args.args
    assert passed_llm is llm
    assert key == API_KEY
    pd.testing.assert_frame_equal(df, DataFrameFactory.build())
    assert conversation == [ChatMessage("user", "hi")]
    assert passed_settings is settings


def test_history_is_trimmed_before_the_agent(api: FastAPI, client: TestClient, dataset_id: str, agent: Any) -> None:
    api.dependency_overrides[get_settings] = lambda: SettingsFactory.build(history_messages=2)
    roles = ["user", "assistant", "user"]
    body = {"messages": [{"role": role, "content": f"m{i}"} for i, role in enumerate(roles)]}

    client.post(_messages_url(dataset_id), json=body, headers=KEY_HEADER)

    assert agent.await_args.args[3] == [ChatMessage("user", "m2")]


@pytest.mark.parametrize("case", AGENT_ERRORS)
def test_agent_errors_become_error_responses(
    client: TestClient, dataset_id: str, agent: Any, case: tuple[type[errors.AnalystError], int, str]
) -> None:
    error_cls, status, code = case
    agent.side_effect = error_cls()

    response = client.post(_messages_url(dataset_id), json=USER_BODY, headers=KEY_HEADER)

    assert response.status_code == status
    assert response.json() == {"code": code, "detail": error_cls.default_detail}
    assert API_KEY not in response.text


def test_unexpected_agent_failure_is_a_generic_500(client: TestClient, dataset_id: str, agent: Any) -> None:
    agent.side_effect = RuntimeError(f"{LEAKY_TEXT} {API_KEY}")

    response = client.post(_messages_url(dataset_id), json=USER_BODY, headers=KEY_HEADER)

    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert LEAKY_TEXT not in response.text
    assert API_KEY not in response.text


def test_unknown_dataset_is_404_and_agent_is_not_called(client: TestClient, agent: Any) -> None:
    response = client.post(_messages_url("nope"), json=USER_BODY, headers=KEY_HEADER)

    assert response.status_code == 404
    assert response.json()["code"] == "dataset_not_found"
    agent.assert_not_awaited()


@pytest.mark.parametrize(
    ("messages", "code"),
    [
        ([], "invalid_messages"),
        ([{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}], "invalid_messages"),
    ],
)
def test_bad_conversation_is_invalid_messages(
    client: TestClient, dataset_id: str, agent: Any, messages: list[dict[str, str]], code: str
) -> None:
    response = client.post(_messages_url(dataset_id), json={"messages": messages}, headers=KEY_HEADER)

    assert response.status_code == 422
    assert response.json()["code"] == code
    agent.assert_not_awaited()


def test_too_long_message_is_rejected(api: FastAPI, client: TestClient, dataset_id: str, agent: Any) -> None:
    api.dependency_overrides[get_settings] = lambda: SettingsFactory.build(max_message_chars=5)
    body = {"messages": [{"role": "user", "content": "x" * 6}]}

    response = client.post(_messages_url(dataset_id), json=body, headers=KEY_HEADER)

    assert response.status_code == 422
    assert response.json()["code"] == "message_too_long"
    agent.assert_not_awaited()


def test_conversation_check_runs_before_dataset_lookup(client: TestClient) -> None:
    response = client.post(_messages_url("nope"), json={"messages": []}, headers=KEY_HEADER)

    assert response.json()["code"] == "invalid_messages"


@pytest.mark.parametrize("headers", [{}, {"X-Groq-Api-Key": "   "}])
def test_missing_key_is_401_even_with_a_bad_body_shape(
    client: TestClient, dataset_id: str, agent: Any, headers: dict[str, str]
) -> None:
    body = {"messages": [{"role": "system", "content": "  "}]}

    response = client.post(_messages_url(dataset_id), json=body, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "missing_api_key"
    agent.assert_not_awaited()


def test_non_ascii_key_is_rejected_before_anything_else(client: TestClient, dataset_id: str, agent: Any) -> None:
    headers = {b"X-Groq-Api-Key": "kéy".encode("latin-1")}

    response = client.post(_messages_url(dataset_id), json=USER_BODY, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_api_key"
    agent.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        {"messages": [{"role": "system", "content": "hi"}]},
        {"messages": [{"role": "tool", "content": "hi"}]},
        {"messages": [{"role": "user", "content": "   "}]},
        {"messages": [{"role": "user", "content": 5}]},
        {"nope": 1},
    ],
)
def test_malformed_body_with_a_key_is_invalid_request(
    client: TestClient, dataset_id: str, agent: Any, body: dict[str, Any]
) -> None:
    response = client.post(_messages_url(dataset_id), json=body, headers=KEY_HEADER)

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    agent.assert_not_awaited()


def test_invalid_json_is_invalid_request_even_without_key(client: TestClient, dataset_id: str) -> None:
    response = client.post(
        _messages_url(dataset_id), content=b"{not json", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_wrong_method_is_405_and_keeps_allow(client: TestClient) -> None:
    response = client.get(UPLOAD_URL)

    assert response.status_code == 405
    assert response.json()["code"] == "method_not_allowed"
    assert "POST" in response.headers["allow"]


def test_unknown_route_is_404(client: TestClient) -> None:
    response = client.get("/api/nope")

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
