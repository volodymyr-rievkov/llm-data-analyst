from typing import Any

from llm_data_analyst.frontend.models import Answer, ChartImage, ColumnSummary, DatasetInfo, ToolStep
from tests.shared.factories.api import AnswerResponseFactory, DatasetResponseFactory


class DatasetInfoFactory:
    @staticmethod
    def build(
        dataset_id: str = "ds1",
        rows: int = 2,
        columns: list[ColumnSummary] | None = None,
        preview: list[dict[str, Any]] | None = None,
    ) -> DatasetInfo:
        overrides: dict[str, Any] = {"dataset_id": dataset_id, "rows": rows}
        if columns is not None:
            overrides["columns"] = [{"name": c.name, "kind": c.kind} for c in columns]
        if preview is not None:
            overrides["preview"] = preview
        return DatasetInfo.model_validate(DatasetResponseFactory.build(**overrides))


class ToolStepFactory:
    @staticmethod
    def build(
        tool: str = "preview_rows",
        args: dict[str, Any] | None = None,
        summary: str = "2 rows",
        is_error: bool = False,
    ) -> ToolStep:
        return ToolStep(tool=tool, args={"n": 2} if args is None else args, summary=summary, is_error=is_error)


class ChartImageFactory:
    @staticmethod
    def build(id: int = 1, title: str = "Sales") -> ChartImage:  # noqa: A002
        return ChartImage.model_validate(AnswerResponseFactory.chart(id=id, title=title))


class AnswerFactory:
    @staticmethod
    def build(
        answer: str = "There are 2 rows.",
        steps: list[ToolStep] | None = None,
        charts: list[ChartImage] | None = None,
    ) -> Answer:
        return Answer(answer=answer, steps=[ToolStepFactory.build()] if steps is None else steps, charts=charts or [])
