import pytest

from llm_data_analyst.settings_utils import require_http_url


@pytest.mark.parametrize("url", ["http://example.com", "https://example.com:8000/path", "http://127.0.0.1:8000"])
def test_valid_url_is_returned_unchanged(url: str) -> None:
    assert require_http_url(url) == url


@pytest.mark.parametrize("url", ["ftp://x", "http://", "localhost:8000", ""])
def test_invalid_url_is_rejected(url: str) -> None:
    with pytest.raises(ValueError, match=r"must be an http\(s\) URL with a host"):
        require_http_url(url)
