from pathlib import Path

import pydantic
import pytest

from llm_data_analyst.backend.config import Settings, get_settings

DEFAULTS = {
    "max_upload_bytes": 5_000_000,
    "dataset_ttl_s": 1800,
    "max_datasets": 10,
    "max_preview_rows": 20,
    "max_result_rows": 50,
    "max_result_chars": 4000,
    "max_cell_chars": 100,
    "chart_top_n": 15,
    "scatter_max_points": 2000,
    "max_charts": 3,
}
ENV_EXAMPLE = Path(__file__).parents[3] / ".env.example"


@pytest.mark.usefixtures("clean_env")
def test_defaults() -> None:
    assert Settings().model_dump() == DEFAULTS


@pytest.mark.parametrize("field", DEFAULTS)
def test_env_overrides_each_field(clean_env: pytest.MonkeyPatch, field: str) -> None:
    clean_env.setenv(f"ANALYST_{field.upper()}", "7")

    assert getattr(Settings(), field) == 7


@pytest.mark.parametrize("field", DEFAULTS)
@pytest.mark.parametrize("value", ["0", "-1", "many"])
def test_invalid_values_are_rejected(clean_env: pytest.MonkeyPatch, field: str, value: str) -> None:
    clean_env.setenv(f"ANALYST_{field.upper()}", value)

    with pytest.raises(pydantic.ValidationError):
        Settings()


def test_unprefixed_variables_are_ignored(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("MAX_DATASETS", "99")

    assert Settings().max_datasets == DEFAULTS["max_datasets"]


def test_reads_dotenv_file_by_default(clean_env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("ANALYST_MAX_DATASETS=3\nSOMETHING_ELSE=1\n", encoding="utf-8")

    assert Settings().max_datasets == 3


def test_real_environment_beats_dotenv_file(clean_env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("ANALYST_MAX_DATASETS=3\n", encoding="utf-8")
    clean_env.setenv("ANALYST_MAX_DATASETS", "4")

    assert Settings().max_datasets == 4


@pytest.mark.usefixtures("clean_env")
def test_settings_are_frozen() -> None:
    with pytest.raises(pydantic.ValidationError):
        Settings().max_datasets = 1


@pytest.mark.usefixtures("clean_env")
def test_get_settings_is_cached() -> None:
    get_settings.cache_clear()

    assert get_settings() is get_settings()
    get_settings.cache_clear()


@pytest.mark.parametrize("field", DEFAULTS)
def test_env_example_lists_every_setting_with_its_default(field: str) -> None:
    line = f"# ANALYST_{field.upper()}={DEFAULTS[field]}"

    assert line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
