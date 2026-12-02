import csv

import pytest

from llm_data_analyst.frontend.assets import SAMPLE_CSV


@pytest.fixture(scope="module")
def rows() -> list[dict[str, str]]:
    with SAMPLE_CSV.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))
