import base64
from typing import Any

from llm_data_analyst.backend.api.schemas import AnswerResponse, ChartOut, DatasetResponse, ErrorResponse
from tests.shared.png import TINY_PNG


class DatasetResponseFactory:
    """Wire body of a dataset upload, built from the backend schema so it cannot drift."""

    @staticmethod
    def build(**overrides: Any) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "dataset_id": "ds1",
            "rows": 2,
            "columns": [{"name": "city", "kind": "text"}, {"name": "qty", "kind": "number"}],
            "preview": [{"city": "Lviv", "qty": 1}, {"city": None, "qty": 2}],
        }
        return DatasetResponse(**(fields | overrides)).model_dump(mode="json")


class AnswerResponseFactory:
    """Wire body of an answer to a question."""

    @staticmethod
    def build(
        answer: str = "There are 2 rows.",
        steps: list[dict[str, Any]] | None = None,
        charts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        default_steps = [{"tool": "preview_rows", "args": {"n": 2}, "summary": "2 rows", "is_error": False}]
        body = {"answer": answer, "steps": default_steps if steps is None else steps, "charts": charts or []}
        return AnswerResponse.model_validate(body).model_dump(mode="json")

    @staticmethod
    def chart(id: int = 1, title: str = "Sales") -> dict[str, Any]:  # noqa: A002
        png_base64 = base64.b64encode(TINY_PNG).decode()
        return ChartOut(id=id, title=title, png_base64=png_base64).model_dump(mode="json")


class ErrorResponseFactory:
    """Wire body of an error."""

    @staticmethod
    def build(code: str = "provider_error") -> dict[str, Any]:
        return ErrorResponse(code=code, detail="backend detail").model_dump(mode="json")
