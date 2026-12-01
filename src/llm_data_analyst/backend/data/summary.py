"""The short description of a dataset that the upload response shows to the user."""

from typing import Any

import numpy as np
import pandas as pd

from llm_data_analyst.backend.data.kinds import column_kind
from llm_data_analyst.backend.domain.models import ColumnInfo, DatasetInfo

PREVIEW_ROWS = 5


def describe_dataset(df: pd.DataFrame) -> DatasetInfo:
    columns = [ColumnInfo(name=str(name), kind=column_kind(df[name])) for name in df.columns]
    rows = df.head(PREVIEW_ROWS).to_dict("records")
    preview = [{str(name): to_json_safe(value) for name, value in row.items()} for row in rows]
    return DatasetInfo(rows=len(df), columns=columns, preview=preview)


def to_json_safe(value: Any) -> Any:  # noqa: ANN401
    """Nulls become None, dates ISO strings and numpy scalars plain Python values."""
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    return value
