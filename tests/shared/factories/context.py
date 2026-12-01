from typing import Any

import pandas as pd

from llm_data_analyst.backend.domain.models import ToolContext
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.frames import DataFrameFactory


class ToolContextFactory:
    """What a tool receives. Defaults to the `sales` frame; extra keywords override settings."""

    @classmethod
    def build(cls, df: pd.DataFrame | None = None, chart_count: int = 0, **settings: Any) -> ToolContext:
        frame = DataFrameFactory.sales() if df is None else df
        return ToolContext(df=frame, settings=SettingsFactory.build(**settings), chart_count=chart_count)
