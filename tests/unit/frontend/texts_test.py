import re

import pytest

from llm_data_analyst.frontend import texts

CYRILLIC = re.compile("[Ѐ-ӿ]")
ERROR_CODES = {
    "missing_api_key",
    "invalid_api_key",
    "file_too_large",
    "invalid_csv",
    "dataset_not_found",
    "message_too_long",
    "rate_limited",
    "provider_error",
    "provider_timeout",
    "agent_timeout",
}


def test_description_says_a_reload_keeps_the_dataset() -> None:
    assert texts.DESCRIPTION.endswith(
        "Reloading the page brings your dataset back while the server still holds it, but starts a new chat."
    )
    assert "clears the dataset" not in texts.DESCRIPTION


@pytest.mark.parametrize(
    ("max_bytes", "expected"),
    [(5_000_000, "CSV file (up to 5 MB)"), (1_500_000, "CSV file (up to 1.5 MB)")],
)
def test_upload_label(max_bytes: int, expected: str) -> None:
    assert texts.upload_label(max_bytes) == expected


@pytest.mark.parametrize(
    ("rows", "columns", "expected"),
    [
        (1, [("a", "number")], "**1 row, 1 column**\n\nColumns: a (number)"),
        (2, [("a", "number")], "**2 rows, 1 column**\n\nColumns: a (number)"),
        (1, [("a", "text"), ("b", "date")], "**1 row, 2 columns**\n\nColumns: a (text), b (date)"),
        (200, [("z", "text"), ("a", "boolean")], "**200 rows, 2 columns**\n\nColumns: z (text), a (boolean)"),
    ],
)
def test_dataset_summary(rows: int, columns: list[tuple[str, str]], expected: str) -> None:
    assert texts.dataset_summary(rows, columns) == expected


def test_error_messages_cover_exactly_the_ten_codes() -> None:
    assert set(texts.ERROR_MESSAGES) == ERROR_CODES


def test_example_questions_are_non_empty_single_item_rows() -> None:
    assert all(len(row) == 1 and row[0].strip() for row in texts.EXAMPLE_QUESTIONS)


def test_an_example_question_is_in_cyrillic() -> None:
    assert any(CYRILLIC.search(row[0]) for row in texts.EXAMPLE_QUESTIONS)


def test_error_title_is_error() -> None:
    assert texts.ERROR_TITLE == "Error"


def test_key_hint_is_a_markdown_link_to_the_groq_keys_page() -> None:
    assert texts.KEY_URL == "https://console.groq.com/keys"
    assert f"Don't have one? [Get a free key]({texts.KEY_URL})." == texts.KEY_INFO
