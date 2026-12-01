import pytest

from llm_data_analyst.backend.domain import errors

ERROR_CODES = [
    (errors.DatasetTooLargeError, "file_too_large"),
    (errors.InvalidCsvError, "invalid_csv"),
    (errors.DatasetNotFoundError, "dataset_not_found"),
    (errors.InvalidMessagesError, "invalid_messages"),
    (errors.MessageTooLongError, "message_too_long"),
    (errors.MissingApiKeyError, "missing_api_key"),
    (errors.InvalidApiKeyError, "invalid_api_key"),
    (errors.RateLimitedError, "rate_limited"),
    (errors.ProviderError, "provider_error"),
    (errors.ProviderTimeoutError, "provider_timeout"),
    (errors.MalformedToolCallError, "malformed_tool_call"),
    (errors.AgentTimeoutError, "agent_timeout"),
]

NEW_DETAILS = [
    (errors.InvalidMessagesError, "The conversation must be a non-empty list whose last message is from the user."),
    (errors.MessageTooLongError, "A message is longer than the allowed limit."),
    (errors.MissingApiKeyError, "No Groq API key was provided. Send it in the X-Groq-Api-Key header."),
    (errors.InvalidApiKeyError, "The Groq API key was rejected."),
    (errors.RateLimitedError, "Groq rate limit reached. Wait a moment and try again."),
    (errors.ProviderError, "The language model service failed or returned an unusable reply."),
    (errors.ProviderTimeoutError, "The language model did not answer in time."),
    (errors.AgentTimeoutError, "The question took too long to answer. Try a simpler question."),
    (errors.MalformedToolCallError, "The model produced a malformed tool call."),
]


@pytest.mark.parametrize(("error_cls", "code"), ERROR_CODES)
def test_error_has_stable_code(error_cls: type[errors.AnalystError], code: str) -> None:
    assert error_cls.code == code


@pytest.mark.parametrize("error_cls", [cls for cls, _ in ERROR_CODES])
def test_error_has_safe_default_detail(error_cls: type[errors.AnalystError]) -> None:
    error = error_cls()

    assert error.detail
    assert str(error) == error.detail


@pytest.mark.parametrize("error_cls", [cls for cls, _ in ERROR_CODES])
def test_error_is_an_analyst_error(error_cls: type[errors.AnalystError]) -> None:
    assert issubclass(error_cls, errors.AnalystError)


def test_error_details_are_unique() -> None:
    details = {error_cls().detail for error_cls, _ in ERROR_CODES}

    assert len(details) == len(ERROR_CODES)


@pytest.mark.parametrize(("error_cls", "detail"), NEW_DETAILS)
def test_new_error_has_the_specified_detail(error_cls: type[errors.AnalystError], detail: str) -> None:
    assert error_cls.default_detail == detail


def test_malformed_tool_call_is_not_a_provider_error() -> None:
    assert not issubclass(errors.MalformedToolCallError, errors.ProviderError)


def test_rate_limited_retry_after_is_unknown_by_default() -> None:
    assert errors.RateLimitedError().retry_after is None


def test_rate_limited_keeps_retry_after_and_the_default_detail() -> None:
    error = errors.RateLimitedError(retry_after=8.5)

    assert error.retry_after == 8.5
    assert error.detail == errors.RateLimitedError.default_detail


def test_rate_limited_accepts_a_custom_detail_and_retry_after() -> None:
    error = errors.RateLimitedError("slow down", retry_after=2)

    assert (error.detail, error.retry_after) == ("slow down", 2)


def test_error_accepts_custom_detail() -> None:
    assert errors.InvalidCsvError("row 3 is broken").detail == "row 3 is broken"


def test_tool_error_is_not_an_analyst_error() -> None:
    assert not issubclass(errors.ToolError, errors.AnalystError)


def test_tool_error_keeps_its_message() -> None:
    assert str(errors.ToolError("unknown column")) == "unknown column"
