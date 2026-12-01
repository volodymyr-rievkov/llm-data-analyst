"""Checks and trims the chat history a client sends before it reaches the model."""

from collections.abc import Sequence
from dataclasses import replace

from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.domain.errors import InvalidMessagesError, MessageTooLongError
from llm_data_analyst.backend.domain.models import ChatMessage


def clean_conversation(messages: Sequence[ChatMessage], settings: Settings) -> list[ChatMessage]:
    """Check the last message, keep the last N, start with a user message, cut older long ones."""
    _check_shape(messages)
    limit = settings.max_message_chars
    _check_last_length(messages[-1], limit)
    kept = _trim(messages, settings.history_messages)
    return [*(_cut(message, limit) for message in kept[:-1]), kept[-1]]


def _check_shape(messages: Sequence[ChatMessage]) -> None:
    if not messages or messages[-1].role != "user":
        raise InvalidMessagesError


def _check_last_length(last: ChatMessage, limit: int) -> None:
    if len(last.content) > limit:
        raise MessageTooLongError


def _trim(messages: Sequence[ChatMessage], keep: int) -> list[ChatMessage]:
    kept = list(messages[-keep:])
    return kept[1:] if kept[0].role == "assistant" else kept


def _cut(message: ChatMessage, limit: int) -> ChatMessage:
    return replace(message, content=message.content[:limit])
