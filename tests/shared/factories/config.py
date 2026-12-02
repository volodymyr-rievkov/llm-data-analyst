from polyfactory.factories.pydantic_factory import ModelFactory

from llm_data_analyst.backend.config import Settings
from llm_data_analyst.frontend.config import FrontendSettings


class SettingsFactory(ModelFactory[Settings]):
    """Settings with sane limits; tests override the one they care about."""

    __model__ = Settings

    max_upload_bytes = 5_000_000
    dataset_ttl_s = 1800
    max_datasets = 10
    max_preview_rows = 20
    max_result_rows = 50
    max_result_chars = 4000
    max_cell_chars = 100
    chart_top_n = 15
    scatter_max_points = 2000
    max_charts = 3
    groq_base_url = "https://api.groq.com/openai/v1"
    model = "openai/gpt-oss-120b"
    reasoning_effort = "low"
    llm_timeout_s = 20.0
    agent_timeout_s = 45.0
    rate_limit_retry_max_s = 15.0
    max_steps = 6
    max_tool_calls_per_step = 4
    history_messages = 10
    max_message_chars = 2000
    answer_language_check = False


class FrontendSettingsFactory(ModelFactory[FrontendSettings]):
    """Frontend settings with fixed test values; tests override the one they care about."""

    __model__ = FrontendSettings

    backend_url = "http://backend.test"
    request_timeout_s = 5.0
    max_upload_bytes = 5_000_000
