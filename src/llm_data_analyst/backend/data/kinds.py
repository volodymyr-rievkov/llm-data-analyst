"""The four column kinds the tools understand, read from a column's pandas dtype."""

import pandas as pd
from pandas.api import types

from llm_data_analyst.backend.domain.models import ColumnKind


def column_kind(series: pd.Series) -> ColumnKind:
    if types.is_bool_dtype(series.dtype):
        return "boolean"
    if types.is_numeric_dtype(series.dtype):
        return "number"
    if types.is_datetime64_any_dtype(series.dtype):
        return "date"
    return "text"
