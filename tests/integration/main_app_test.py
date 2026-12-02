"""The combined app: the real API and the real Gradio page behind one ASGI app."""

from fastapi.testclient import TestClient

from llm_data_analyst.frontend import texts
from llm_data_analyst.frontend.assets import SAMPLE_CSV
from llm_data_analyst.frontend.ui import PAGE_CSS
from llm_data_analyst.main import ENGLISH_LOCALE_SCRIPT


def test_api_health_is_not_shadowed_by_the_page(combined_app_client: TestClient) -> None:
    response = combined_app_client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_root_serves_the_page_with_its_title(combined_app_client: TestClient) -> None:
    response = combined_app_client.get("/")

    assert response.status_code == 200
    assert texts.PAGE_TITLE in response.text  # Gradio 6 holds the title only in its embedded config


def test_the_page_config_carries_the_css_that_hides_the_chat_buttons(combined_app_client: TestClient) -> None:
    assert combined_app_client.get("/config").json()["css"] == PAGE_CSS


def test_the_page_forces_english_before_the_gradio_module_script(combined_app_client: TestClient) -> None:
    html = combined_app_client.get("/").text

    assert html.count(ENGLISH_LOCALE_SCRIPT) == 1
    assert html.index(ENGLISH_LOCALE_SCRIPT) < html.index('<script type="module"')


def test_an_upload_through_the_combined_app_works(combined_app_client: TestClient) -> None:
    files = {"file": (SAMPLE_CSV.name, SAMPLE_CSV.read_bytes(), "text/csv")}

    response = combined_app_client.post("/api/v1/datasets", files=files)

    assert response.status_code == 200
    assert response.json()["rows"] == 200


def test_a_stored_dataset_can_be_read_again_through_the_combined_app(combined_app_client: TestClient) -> None:
    files = {"file": (SAMPLE_CSV.name, SAMPLE_CSV.read_bytes(), "text/csv")}
    uploaded = combined_app_client.post("/api/v1/datasets", files=files)

    response = combined_app_client.get(f"/api/v1/datasets/{uploaded.json()['dataset_id']}")

    assert response.status_code == 200
    assert response.json() == uploaded.json()
