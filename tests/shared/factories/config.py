from polyfactory.factories.pydantic_factory import ModelFactory

from llm_data_analyst.backend.config import Settings


class SettingsFactory(ModelFactory[Settings]):
    __model__ = Settings
