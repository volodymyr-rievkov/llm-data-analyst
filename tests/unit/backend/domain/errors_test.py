import pytest

from llm_data_analyst.backend.domain import errors

ERROR_CODES = [
    (errors.DatasetTooLargeError, "file_too_large"),
    (errors.InvalidCsvError, "invalid_csv"),
    (errors.DatasetNotFoundError, "dataset_not_found"),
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


def test_error_accepts_custom_detail() -> None:
    assert errors.InvalidCsvError("row 3 is broken").detail == "row 3 is broken"


def test_tool_error_is_not_an_analyst_error() -> None:
    assert not issubclass(errors.ToolError, errors.AnalystError)


def test_tool_error_keeps_its_message() -> None:
    assert str(errors.ToolError("unknown column")) == "unknown column"
