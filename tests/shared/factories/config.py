from polyfactory.factories.pydantic_factory import ModelFactory

from llm_data_analyst.backend.config import Settings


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
