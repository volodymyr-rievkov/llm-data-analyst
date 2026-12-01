import os
from pathlib import Path

import pytest

from tests.unit.mocks import FakeClock


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    """Start from the defaults: no ANALYST_* variables and an empty working dir (so no .env)."""
    for name in [n for n in os.environ if n.startswith("ANALYST_")]:
        monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)
    return monkeypatch


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()
