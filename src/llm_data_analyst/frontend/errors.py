"""Errors carrying a message that is safe to show to the user."""


class FrontendError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class InvalidInputError(FrontendError):
    """A check before any request failed."""


class RequestFailedError(FrontendError):
    """The backend call failed or returned something unusable."""


class DatasetExpiredError(RequestFailedError):
    """The backend no longer holds the dataset (`dataset_not_found`)."""
