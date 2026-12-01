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
    "groq_base_url": "https://api.groq.com/openai/v1",
    "model": "openai/gpt-oss-120b",
    "reasoning_effort": "low",
    "llm_timeout_s": 20,
    "agent_timeout_s": 45,
    "rate_limit_retry_max_s": 15,
    "max_steps": 6,
    "max_tool_calls_per_step": 4,
    "history_messages": 10,
    "max_message_chars": 2000,
    "answer_language_check": True,
}
NUMERIC_FIELDS = [
    field for field, default in DEFAULTS.items() if isinstance(default, int | float) and not isinstance(default, bool)
]
POSITIVE_FIELDS = [field for field in NUMERIC_FIELDS if field != "rate_limit_retry_max_s"]
ENV_EXAMPLE = Path(__file__).parents[3] / ".env.example"


@pytest.mark.usefixtures("clean_env")
def test_defaults() -> None:
    assert Settings().model_dump() == DEFAULTS


@pytest.mark.parametrize("field", NUMERIC_FIELDS)
def test_env_overrides_each_numeric_field(clean_env: pytest.MonkeyPatch, field: str) -> None:
    clean_env.setenv("ANALYST_AGENT_TIMEOUT_S", "100")  # keeps the timeout ordering valid
    clean_env.setenv(f"ANALYST_{field.upper()}", "70")

    assert getattr(Settings(), field) == 70


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("groq_base_url", "http://localhost:9000/v1"),
        ("model", "llama-3.3-70b"),
        ("reasoning_effort", "none"),
        ("reasoning_effort", "low"),
        ("reasoning_effort", "high"),
    ],
)
def test_env_overrides_each_text_field(clean_env: pytest.MonkeyPatch, field: str, value: str) -> None:
    clean_env.setenv(f"ANALYST_{field.upper()}", value)

    assert getattr(Settings(), field) == value


def test_env_overrides_answer_language_check(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ANALYST_ANSWER_LANGUAGE_CHECK", "false")

    assert Settings().answer_language_check is False


@pytest.mark.parametrize("field", POSITIVE_FIELDS)
@pytest.mark.parametrize("value", ["0", "-1", "many"])
def test_invalid_values_are_rejected(clean_env: pytest.MonkeyPatch, field: str, value: str) -> None:
    clean_env.setenv(f"ANALYST_{field.upper()}", value)

    with pytest.raises(pydantic.ValidationError):
        Settings()


def test_rate_limit_retry_max_zero_is_allowed(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ANALYST_RATE_LIMIT_RETRY_MAX_S", "0")

    assert Settings().rate_limit_retry_max_s == 0


@pytest.mark.parametrize("value", ["-1", "-0.1", "many"])
def test_rate_limit_retry_max_negative_or_text_is_rejected(clean_env: pytest.MonkeyPatch, value: str) -> None:
    clean_env.setenv("ANALYST_RATE_LIMIT_RETRY_MAX_S", value)

    with pytest.raises(pydantic.ValidationError):
        Settings()


@pytest.mark.parametrize("value", ["ftp://api.example.com", "api.groq.com", "http://", "https:///v1", ""])
def test_bad_base_url_is_rejected(clean_env: pytest.MonkeyPatch, value: str) -> None:
    clean_env.setenv("ANALYST_GROQ_BASE_URL", value)

    with pytest.raises(pydantic.ValidationError):
        Settings()


def test_empty_model_is_rejected(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ANALYST_MODEL", "")

    with pytest.raises(pydantic.ValidationError):
        Settings()


@pytest.mark.parametrize("value", ["", "max", "LOW", "off"])
def test_bad_reasoning_effort_is_rejected(clean_env: pytest.MonkeyPatch, value: str) -> None:
    clean_env.setenv("ANALYST_REASONING_EFFORT", value)

    with pytest.raises(pydantic.ValidationError):
        Settings()


def test_agent_timeout_below_llm_timeout_is_rejected(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ANALYST_LLM_TIMEOUT_S", "30")
    clean_env.setenv("ANALYST_AGENT_TIMEOUT_S", "29.9")

    with pytest.raises(pydantic.ValidationError):
        Settings()


def test_agent_timeout_equal_to_llm_timeout_is_allowed(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ANALYST_LLM_TIMEOUT_S", "30")
    clean_env.setenv("ANALYST_AGENT_TIMEOUT_S", "30")

    assert Settings().agent_timeout_s == 30


def test_timeouts_accept_fractions(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ANALYST_LLM_TIMEOUT_S", "0.05")
    clean_env.setenv("ANALYST_AGENT_TIMEOUT_S", "0.05")

    assert Settings().llm_timeout_s == 0.05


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
