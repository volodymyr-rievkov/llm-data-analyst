"""Helpers shared by the backend and frontend settings."""

from urllib.parse import urlparse


def require_http_url(value: str) -> str:
    """The URL must be http(s) with a host; the string is returned unchanged."""
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        msg = "must be an http(s) URL with a host"
        raise ValueError(msg)
    return value
