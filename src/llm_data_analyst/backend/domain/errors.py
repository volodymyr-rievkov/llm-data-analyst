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


class ToolError(Exception):
    """A tool refused its arguments. The message goes back to the model so it can retry."""
