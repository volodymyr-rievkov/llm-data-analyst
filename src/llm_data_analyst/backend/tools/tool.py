"""What every tool is made of: a name, a description for the model, an arguments model and a function."""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from llm_data_analyst.backend.domain.models import ToolContext, ToolOutput


class ToolArgs(BaseModel):
    """Base for every arguments model: unknown fields are rejected, so a typo reaches the model as an error."""

    model_config = ConfigDict(extra="forbid")


class NoArgs(ToolArgs):
    """For tools that take nothing."""


@dataclass(frozen=True)
class Tool[A: ToolArgs]:
    """The JSON schema the model sees comes from `args_model`, so schema and validation cannot drift apart."""

    name: str
    description: str
    args_model: type[A]
    run: Callable[[ToolContext, A], ToolOutput]
