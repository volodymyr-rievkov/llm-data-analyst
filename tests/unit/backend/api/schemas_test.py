import pydantic
import pytest

from llm_data_analyst.backend.api.schemas import (
    AnswerResponse,
    ChartOut,
    ColumnOut,
    DatasetResponse,
    ErrorResponse,
    HealthResponse,
    MessageIn,
    MessagesRequest,
    StepOut,
)


def test_message_is_stripped() -> None:
    assert MessageIn(role="user", content="  hi \n").content == "hi"


@pytest.mark.parametrize("role", ["system", "tool", "", "User"])
def test_message_rejects_other_roles(role: str) -> None:
    with pytest.raises(pydantic.ValidationError):
        MessageIn.model_validate({"role": role, "content": "hi"})


@pytest.mark.parametrize("content", ["", "   ", "\n\t"])
def test_message_rejects_blank_content(content: str) -> None:
    with pytest.raises(pydantic.ValidationError):
        MessageIn.model_validate({"role": "user", "content": content})


def test_message_rejects_non_string_content() -> None:
    with pytest.raises(pydantic.ValidationError):
        MessageIn.model_validate({"role": "user", "content": 5})


def test_request_needs_a_messages_list() -> None:
    with pytest.raises(pydantic.ValidationError):
        MessagesRequest.model_validate({})
    assert MessagesRequest.model_validate({"messages": []}).messages == []


def test_response_shapes() -> None:
    assert ColumnOut(name="a", kind="text").model_dump() == {"name": "a", "kind": "text"}
    assert DatasetResponse(
        dataset_id="d", rows=1, columns=[ColumnOut(name="a", kind="number")], preview=[{"a": 1}]
    ).model_dump() == {
        "dataset_id": "d",
        "rows": 1,
        "columns": [{"name": "a", "kind": "number"}],
        "preview": [{"a": 1}],
    }
    step = StepOut(tool="t", args={"x": 1}, summary="s", is_error=True)
    chart = ChartOut(id=1, title="c", png_base64="AA==")
    assert AnswerResponse(answer="a", steps=[step], charts=[chart]).model_dump() == {
        "answer": "a",
        "steps": [{"tool": "t", "args": {"x": 1}, "summary": "s", "is_error": True}],
        "charts": [{"id": 1, "title": "c", "png_base64": "AA=="}],
    }
    assert ErrorResponse(code="c", detail="d").model_dump() == {"code": "c", "detail": "d"}
    assert HealthResponse().model_dump() == {"status": "ok"}
