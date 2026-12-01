"""Small statistics shared by several tools."""

import pandas as pd

MIN_PAIR_ROWS = 3


def pearson(shared: pd.DataFrame) -> float | None:
    """Pearson r of the first two columns, or None with too few rows or no variation."""
    if len(shared) < MIN_PAIR_ROWS:
        return None
    r = shared.iloc[:, 0].corr(shared.iloc[:, 1])
    return None if pd.isna(r) else float(r)
