import json
import logging

import pytest
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request

from llm_data_analyst.backend.api.errors import (
    analyst_error_handler,
    http_error_handler,
    unexpected_error_handler,
    validation_error_handler,
)
from llm_data_analyst.backend.domain import errors

REQUEST = Request({"type": "http"})
LEAKY_TEXT = "secret-user-text"

# Mirrors the error table in specs/agent-api/SPEC.md.
EXPECTED = [
    (errors.DatasetTooLargeError, 413),
    (errors.InvalidCsvError, 422),
    (errors.DatasetNotFoundError, 404),
    (errors.InvalidMessagesError, 422),
    (errors.MessageTooLongError, 422),
    (errors.MissingApiKeyError, 401),
    (errors.InvalidApiKeyError, 401),
    (errors.RateLimitedError, 429),
    (errors.ProviderError, 502),
    (errors.ProviderTimeoutError, 504),
    (errors.AgentTimeoutError, 504),
    (errors.MalformedToolCallError, 500),
    (errors.AnalystError, 500),
]


@pytest.mark.parametrize(("error_cls", "status"), EXPECTED)
async def test_maps_domain_error_to_status_code_and_detail(error_cls: type[errors.AnalystError], status: int) -> None:
    error = error_cls()

    response = await analyst_error_handler(REQUEST, error)

    assert response.status_code == status
    assert json.loads(bytes(response.body)) == {"code": error.code, "detail": error.detail}


async def test_subclass_of_a_mapped_error_inherits_its_status() -> None:
    class CustomRateLimitError(errors.RateLimitedError):
        code = "custom_rate_limit"

    response = await analyst_error_handler(REQUEST, CustomRateLimitError())

    assert response.status_code == 429
    assert json.loads(bytes(response.body))["code"] == "custom_rate_limit"


async def test_validation_error_is_invalid_request_without_echoing_input() -> None:
    exc = RequestValidationError([{"type": "string_type", "loc": ("body", "text"), "msg": "bad", "input": LEAKY_TEXT}])

    response = await validation_error_handler(REQUEST, exc)

    body = json.loads(bytes(response.body))
    assert response.status_code == 422
    assert body == {"code": "invalid_request", "detail": "The request body is malformed."}


async def test_unexpected_error_is_a_generic_500_without_leaking_its_message(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        response = await unexpected_error_handler(REQUEST, RuntimeError(LEAKY_TEXT))

    body = json.loads(bytes(response.body))
    assert response.status_code == 500
    assert body == {"code": "internal_error", "detail": "Something went wrong on the server."}
    assert LEAKY_TEXT not in caplog.text
    assert "RuntimeError" in caplog.text


@pytest.mark.parametrize(
    ("status", "code"),
    [(404, "not_found"), (405, "method_not_allowed"), (418, "http_error"), (500, "http_error")],
)
async def test_http_error_uses_the_error_body_and_keeps_its_status(status: int, code: str) -> None:
    response = await http_error_handler(REQUEST, HTTPException(status_code=status, detail=LEAKY_TEXT))

    body = json.loads(bytes(response.body))
    assert response.status_code == status
    assert body["code"] == code
    assert body["detail"]
    assert LEAKY_TEXT not in json.dumps(body)


async def test_http_error_keeps_its_headers() -> None:
    response = await http_error_handler(REQUEST, HTTPException(status_code=405, headers={"Allow": "POST"}))

    assert response.headers["allow"] == "POST"


@pytest.mark.parametrize(("retry_after", "header"), [(8.0, "8"), (8.2, "9"), (0.0, "1"), (0.3, "1"), (21.0, "21")])
async def test_rate_limit_with_retry_after_sets_the_header_rounded_up_and_at_least_one(
    retry_after: float, header: str
) -> None:
    response = await analyst_error_handler(REQUEST, errors.RateLimitedError(retry_after=retry_after))

    assert response.headers["retry-after"] == header
    assert json.loads(bytes(response.body)) == {
        "code": errors.RateLimitedError.code,
        "detail": errors.RateLimitedError().detail,
    }


async def test_rate_limit_without_retry_after_has_no_such_header() -> None:
    response = await analyst_error_handler(REQUEST, errors.RateLimitedError())

    assert "retry-after" not in response.headers


async def test_other_errors_have_no_retry_after_header() -> None:
    response = await analyst_error_handler(REQUEST, errors.ProviderError())

    assert "retry-after" not in response.headers
