import pytest

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.tools.limits import resolve_limit
from tests.shared.factories.config import SettingsFactory


def test_no_limit_gives_the_tools_default() -> None:
    assert resolve_limit(None, default=10, settings=SettingsFactory.build(max_result_rows=50)) == 10


def test_the_default_never_exceeds_the_row_cap() -> None:
    assert resolve_limit(None, default=10, settings=SettingsFactory.build(max_result_rows=5)) == 5


@pytest.mark.parametrize("limit", [1, 7, 50])
def test_a_limit_inside_the_range_is_kept(limit: int) -> None:
    assert resolve_limit(limit, default=10, settings=SettingsFactory.build(max_result_rows=50)) == limit


@pytest.mark.parametrize("limit", [0, -3, 51])
def test_a_limit_outside_the_range_says_what_is_allowed(limit: int) -> None:
    with pytest.raises(ToolError, match="between 1 and 50"):
        resolve_limit(limit, default=10, settings=SettingsFactory.build(max_result_rows=50))
