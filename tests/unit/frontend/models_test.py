import base64
from typing import Any

import pydantic
import pytest

from llm_data_analyst.frontend.models import Answer, ChartImage, ColumnSummary, DatasetInfo, ToolStep
from tests.shared.png import TINY_PNG, png_size

PNG_B64 = base64.b64encode(TINY_PNG).decode()


def _answer_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "answer": "Done.",
        "steps": [{"tool": "aggregate", "args": {"agg": "count"}, "summary": "ok", "is_error": False}],
        "charts": [{"id": 1, "title": "Sales", "png_base64": PNG_B64}],
    }
    return body | overrides


def test_tiny_png_is_a_valid_one_pixel_png() -> None:
    assert png_size(TINY_PNG) == (1, 1)


def test_dataset_info_parses() -> None:
    info = DatasetInfo.model_validate(
        {
            "dataset_id": "ds1",
            "rows": 2,
            "columns": [{"name": "city", "kind": "text"}],
            "preview": [{"city": "Lviv"}, {"city": None}],
        }
    )

    assert info.dataset_id == "ds1"
    assert info.rows == 2
    assert info.columns == [ColumnSummary(name="city", kind="text")]
    assert info.preview == [{"city": "Lviv"}, {"city": None}]


def test_answer_parses_and_decodes_the_png() -> None:
    answer = Answer.model_validate(_answer_body())

    assert answer.answer == "Done."
    assert answer.steps == [ToolStep(tool="aggregate", args={"agg": "count"}, summary="ok", is_error=False)]
    assert answer.charts[0].png == TINY_PNG
    assert (answer.charts[0].id, answer.charts[0].title) == (1, "Sales")


def test_empty_steps_and_charts_are_valid() -> None:
    answer = Answer.model_validate(_answer_body(steps=[], charts=[]))

    assert answer.steps == []
    assert answer.charts == []


def test_invalid_base64_is_a_validation_error() -> None:
    with pytest.raises(pydantic.ValidationError):
        ChartImage.model_validate({"id": 1, "title": "t", "png_base64": "not base64!!"})


@pytest.mark.parametrize("value", [None, 123, b"abc", ["a"]])
def test_non_string_png_is_a_validation_error(value: object) -> None:
    with pytest.raises(pydantic.ValidationError):
        ChartImage.model_validate({"id": 1, "title": "t", "png_base64": value})


@pytest.mark.parametrize("missing", ["answer", "steps", "charts"])
def test_missing_answer_fields_are_rejected(missing: str) -> None:
    body = _answer_body()
    del body[missing]

    with pytest.raises(pydantic.ValidationError):
        Answer.model_validate(body)


def test_missing_png_field_is_rejected() -> None:
    with pytest.raises(pydantic.ValidationError):
        ChartImage.model_validate({"id": 1, "title": "t"})


def test_extra_fields_are_ignored() -> None:
    answer = Answer.model_validate(_answer_body(extra="x"))

    assert not hasattr(answer, "extra")


def test_models_are_frozen() -> None:
    step = ToolStep(tool="t", args={}, summary="s", is_error=False)

    with pytest.raises(pydantic.ValidationError):
        step.tool = "other"
