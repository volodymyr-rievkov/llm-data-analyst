import pydantic
import pytest

from llm_data_analyst.frontend.models import Answer, ChartImage, ColumnSummary, DatasetInfo, ToolStep
from tests.shared.factories.api import AnswerResponseFactory, DatasetResponseFactory
from tests.shared.png import TINY_PNG, png_size


def test_tiny_png_is_a_valid_one_pixel_png() -> None:
    assert png_size(TINY_PNG) == (1, 1)


def test_dataset_info_parses() -> None:
    body = DatasetResponseFactory.build()

    info = DatasetInfo.model_validate(body)

    assert info.dataset_id == body["dataset_id"]
    assert info.rows == body["rows"]
    assert info.columns == [ColumnSummary(**column) for column in body["columns"]]
    assert info.preview == body["preview"]


def test_answer_parses_and_decodes_the_png() -> None:
    chart = AnswerResponseFactory.chart()
    body = AnswerResponseFactory.build(charts=[chart])

    answer = Answer.model_validate(body)

    assert answer.answer == body["answer"]
    assert answer.steps == [ToolStep(**body["steps"][0])]
    assert answer.charts[0].png == TINY_PNG
    assert (answer.charts[0].id, answer.charts[0].title) == (chart["id"], chart["title"])


def test_empty_steps_and_charts_are_valid() -> None:
    answer = Answer.model_validate(AnswerResponseFactory.build(steps=[], charts=[]))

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
    body = AnswerResponseFactory.build(charts=[AnswerResponseFactory.chart()])
    del body[missing]

    with pytest.raises(pydantic.ValidationError):
        Answer.model_validate(body)


def test_missing_png_field_is_rejected() -> None:
    with pytest.raises(pydantic.ValidationError):
        ChartImage.model_validate({"id": 1, "title": "t"})


def test_extra_fields_are_ignored() -> None:
    answer = Answer.model_validate(AnswerResponseFactory.build() | {"extra": "x"})

    assert not hasattr(answer, "extra")


def test_models_are_frozen() -> None:
    step = ToolStep(tool="t", args={}, summary="s", is_error=False)

    with pytest.raises(pydantic.ValidationError):
        step.tool = "other"
