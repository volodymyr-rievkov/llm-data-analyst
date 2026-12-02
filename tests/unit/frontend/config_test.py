import tempfile
from pathlib import Path

import pydantic
import pytest

from llm_data_analyst.backend.config import Settings
from llm_data_analyst.frontend.config import FrontendSettings, charts_dir, get_frontend_settings
from tests.shared.paths import ENV_EXAMPLE

ENV_EXAMPLE_LINES = [
    "# Frontend: leave BACKEND_URL unset to call the API in the same process (any port works).",
    "# Set it only to use an API running elsewhere.",
    "# ANALYST_BACKEND_URL=http://127.0.0.1:8000",
    "# Seconds the page waits for one backend call (keep it above ANALYST_AGENT_TIMEOUT_S)",
    "# ANALYST_REQUEST_TIMEOUT_S=55",
]


@pytest.mark.usefixtures("clean_env")
def test_defaults() -> None:
    settings = FrontendSettings()

    assert settings.backend_url is None  # None = talk to the backend in the same process
    assert settings.request_timeout_s == 55
    assert settings.max_upload_bytes == 5_000_000


@pytest.mark.usefixtures("clean_env")
def test_max_upload_bytes_default_matches_the_backend() -> None:
    assert FrontendSettings().max_upload_bytes == Settings().max_upload_bytes


def test_env_overrides_defaults(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ANALYST_BACKEND_URL", "http://backend.test:9000")
    clean_env.setenv("ANALYST_REQUEST_TIMEOUT_S", "4.5")
    clean_env.setenv("ANALYST_MAX_UPLOAD_BYTES", "1234")

    settings = FrontendSettings()

    assert settings.backend_url == "http://backend.test:9000"
    assert settings.request_timeout_s == 4.5
    assert settings.max_upload_bytes == 1234


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ANALYST_BACKEND_URL", ""),
        ("ANALYST_BACKEND_URL", "not a url"),
        ("ANALYST_BACKEND_URL", "ftp://backend.test"),
        ("ANALYST_REQUEST_TIMEOUT_S", "0"),
        ("ANALYST_REQUEST_TIMEOUT_S", "-1"),
        ("ANALYST_REQUEST_TIMEOUT_S", "soon"),
        ("ANALYST_MAX_UPLOAD_BYTES", "0"),
        ("ANALYST_MAX_UPLOAD_BYTES", "-5"),
    ],
)
def test_invalid_values_are_rejected(clean_env: pytest.MonkeyPatch, name: str, value: str) -> None:
    clean_env.setenv(name, value)

    with pytest.raises(pydantic.ValidationError):
        FrontendSettings()


def test_unprefixed_variables_are_ignored(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("BACKEND_URL", "http://wrong.test")

    assert FrontendSettings().backend_url is None


def test_reads_dotenv_file_by_default(clean_env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("ANALYST_BACKEND_URL=http://from-file.test\n", encoding="utf-8")

    assert FrontendSettings().backend_url == "http://from-file.test"


@pytest.mark.usefixtures("clean_env")
def test_get_frontend_settings_is_cached() -> None:
    get_frontend_settings.cache_clear()

    assert get_frontend_settings() is get_frontend_settings()
    get_frontend_settings.cache_clear()


def test_charts_dir_is_under_the_system_temp_dir() -> None:
    assert charts_dir().parent == Path(tempfile.gettempdir())


@pytest.mark.parametrize("line", ENV_EXAMPLE_LINES)
def test_env_example_lists_the_frontend_settings(line: str) -> None:
    assert line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
