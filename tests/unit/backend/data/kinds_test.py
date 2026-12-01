import pandas as pd
import pytest

from llm_data_analyst.backend.data.kinds import column_kind


@pytest.mark.parametrize(
    ("series", "kind"),
    [
        (pd.Series([1, 2]), "number"),
        (pd.Series([1.5, None]), "number"),
        (pd.Series([1, None], dtype="Int64"), "number"),
        (pd.Series([True, None], dtype="boolean"), "boolean"),
        (pd.Series([True, False]), "boolean"),
        (pd.to_datetime(pd.Series(["2024-03-05", None])), "date"),
        (pd.Series(["a", None], dtype="str"), "text"),
        (pd.Series(["a", "b"], dtype=object), "text"),
    ],
)
def test_column_kind_follows_the_dtype(series: pd.Series, kind: str) -> None:
    assert column_kind(series) == kind
