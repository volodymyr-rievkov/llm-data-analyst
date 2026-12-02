import pytest

from llm_data_analyst.frontend.errors import DatasetExpiredError, FrontendError, InvalidInputError, RequestFailedError

ALL_ERRORS = [FrontendError, InvalidInputError, RequestFailedError, DatasetExpiredError]


@pytest.mark.parametrize("error_class", ALL_ERRORS)
def test_error_carries_a_user_facing_message(error_class: type[FrontendError]) -> None:
    error = error_class("Check your Groq API key.")

    assert error.message == "Check your Groq API key."
    assert str(error) == "Check your Groq API key."


@pytest.mark.parametrize("error_class", [InvalidInputError, RequestFailedError, DatasetExpiredError])
def test_specific_errors_are_frontend_errors(error_class: type[FrontendError]) -> None:
    assert issubclass(error_class, FrontendError)


def test_dataset_expired_is_a_request_failure() -> None:
    assert issubclass(DatasetExpiredError, RequestFailedError)


def test_invalid_input_is_not_a_request_failure() -> None:
    assert not issubclass(InvalidInputError, RequestFailedError)
