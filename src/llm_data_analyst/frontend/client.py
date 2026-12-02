"""HTTP client for the backend API; turns every failure into a user-facing error."""

import urllib.parse
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.errors import DatasetExpiredError, RequestFailedError
from llm_data_analyst.frontend.models import Answer, DatasetInfo, Message

DATASETS_PATH = "/api/v1/datasets"
KEY_HEADER = "X-Groq-Api-Key"


class BackendClient:
    def __init__(self, base_url: str, timeout: float, http: httpx.AsyncClient) -> None:
        self._datasets_url = f"{base_url.rstrip('/')}{DATASETS_PATH}"
        self._timeout = timeout
        self._http = http

    async def upload_dataset(self, filename: str, content: bytes) -> DatasetInfo:
        response = await self._send("POST", self._datasets_url, files={"file": (filename, content, "text/csv")})
        return _parse(DatasetInfo, response)

    async def get_dataset(self, dataset_id: str) -> DatasetInfo:
        response = await self._send("GET", self._dataset_url(dataset_id))
        return _parse(DatasetInfo, response)

    async def ask(self, dataset_id: str, messages: list[Message], api_key: str) -> Answer:
        url = f"{self._dataset_url(dataset_id)}/messages"
        response = await self._send("POST", url, headers={KEY_HEADER: api_key}, json={"messages": messages})
        return _parse(Answer, response)

    def _dataset_url(self, dataset_id: str) -> str:
        return f"{self._datasets_url}/{urllib.parse.quote(dataset_id, safe='')}"

    async def _send(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, list[Message]] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
    ) -> httpx.Response:
        try:
            response = await self._http.request(
                method, url, headers=headers, json=json, files=files, timeout=self._timeout
            )
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeEncodeError):
            # `from None` drops the original error: its message may quote the key.
            raise RequestFailedError(texts.MSG_GENERIC) from None
        if not response.is_success:
            raise _error_for(response)
        return response


def _json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _parse[ModelT: BaseModel](model: type[ModelT], response: httpx.Response) -> ModelT:
    try:
        return model.model_validate(_json_object(response))
    except ValidationError:
        raise RequestFailedError(texts.MSG_GENERIC) from None


def _error_for(response: httpx.Response) -> RequestFailedError:
    code = _json_object(response).get("code")
    if code == "dataset_not_found":
        return DatasetExpiredError(texts.MSG_DATASET_EXPIRED)
    if code == "rate_limited":
        return RequestFailedError(_rate_limit_message(response))
    message = texts.ERROR_MESSAGES.get(code, texts.MSG_GENERIC) if isinstance(code, str) else texts.MSG_GENERIC
    return RequestFailedError(message)


def _rate_limit_message(response: httpx.Response) -> str:
    wait = response.headers.get("Retry-After", "")
    if wait.isdigit() and int(wait) >= 1:
        return texts.MSG_RATE_LIMITED_WAIT.format(seconds=int(wait))
    return texts.MSG_RATE_LIMITED
