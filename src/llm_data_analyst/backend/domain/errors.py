"""Domain errors: a stable machine `code` and a safe, generic `detail`. HTTP mapping lives in the API layer."""


class AnalystError(Exception):
    code = "analyst_error"
    default_detail = "The request could not be processed."

    def __init__(self, detail: str | None = None) -> None:
        self.detail = detail or self.default_detail
        super().__init__(self.detail)


class DatasetTooLargeError(AnalystError):
    code = "file_too_large"
    default_detail = "The file is larger than the allowed limit."


class InvalidCsvError(AnalystError):
    code = "invalid_csv"
    default_detail = "The file is not a readable CSV."


class DatasetNotFoundError(AnalystError):
    code = "dataset_not_found"
    default_detail = "The dataset was not found. It may have expired, so upload the file again."


class InvalidMessagesError(AnalystError):
    code = "invalid_messages"
    default_detail = "The conversation must be a non-empty list whose last message is from the user."


class MessageTooLongError(AnalystError):
    code = "message_too_long"
    default_detail = "A message is longer than the allowed limit."


class MissingApiKeyError(AnalystError):
    code = "missing_api_key"
    default_detail = "No Groq API key was provided. Send it in the X-Groq-Api-Key header."


class InvalidApiKeyError(AnalystError):
    code = "invalid_api_key"
    default_detail = "The Groq API key was rejected."


class RateLimitedError(AnalystError):
    code = "rate_limited"
    default_detail = "Groq rate limit reached. Wait a moment and try again."

    def __init__(self, detail: str | None = None, *, retry_after: float | None = None) -> None:
        super().__init__(detail)
        self.retry_after = retry_after


class ProviderError(AnalystError):
    code = "provider_error"
    default_detail = "The language model service failed or returned an unusable reply."


class ProviderTimeoutError(AnalystError):
    code = "provider_timeout"
    default_detail = "The language model did not answer in time."


class MalformedToolCallError(AnalystError):
    code = "malformed_tool_call"
    default_detail = "The model produced a malformed tool call."


class AgentTimeoutError(AnalystError):
    code = "agent_timeout"
    default_detail = "The question took too long to answer. Try a simpler question."


class ToolError(Exception):
    """A tool refused its arguments. The message goes back to the model so it can retry."""
