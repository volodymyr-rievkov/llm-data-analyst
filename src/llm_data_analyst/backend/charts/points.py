"""Prepares the raw numbers behind histogram and scatter charts."""

import numpy as np
import pandas as pd

_SAMPLE_SEED = 0


def histogram_table(values: pd.Series, bins: int) -> pd.DataFrame:
    """Equal-width bins as from/to/count; the last bin includes the maximum."""
    counts, edges = np.histogram(values.to_numpy(dtype="float64"), bins=bins)
    return pd.DataFrame({"from": edges[:-1], "to": edges[1:], "count": counts})


def sample_pairs(pairs: pd.DataFrame, max_points: int) -> pd.DataFrame:
    """At most `max_points` rows, chosen with a fixed seed and kept in the original order."""
    if len(pairs) <= max_points:
        return pairs
    return pairs.sample(n=max_points, random_state=_SAMPLE_SEED).sort_index()
