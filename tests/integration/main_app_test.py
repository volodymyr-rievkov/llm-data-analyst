"""The combined app: the real API and the real Gradio page behind one ASGI app."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.assets import SAMPLE_CSV
from llm_data_analyst.main import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:  # `with` runs the lifespans
        yield test_client


def test_api_health_is_not_shadowed_by_the_page(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_root_serves_the_page_with_its_title(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert texts.PAGE_TITLE in response.text  # Gradio 6 holds the title only in its embedded config


def test_an_upload_through_the_combined_app_works(client: TestClient) -> None:
    files = {"file": (SAMPLE_CSV.name, SAMPLE_CSV.read_bytes(), "text/csv")}

    response = client.post("/api/v1/datasets", files=files)

    assert response.status_code == 200
    assert response.json()["rows"] == 200
