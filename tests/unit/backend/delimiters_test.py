import pytest

from llm_data_analyst.backend.delimiters import (
    ANSWER_CLOSE,
    ANSWER_OPEN,
    CHECK_TAGS,
    DATA_CLOSE,
    DATA_OPEN,
    QUESTION_CLOSE,
    QUESTION_OPEN,
    strip_tags,
)


def test_tags_are_the_data_fences() -> None:
    assert (DATA_OPEN, DATA_CLOSE) == ("<data>", "</data>")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("plain text", "plain text"),
        ("", ""),
        ("a<data>b</data>c", "abc"),
        ("</data></data>", ""),
        ("<da<data>ta>", ""),
        ("<</data>/data>", ""),
        ("<<da<data>ta>data>", ""),
        ("<DATA>kept</DATA>", "<DATA>kept</DATA>"),
        ("<data", "<data"),
        ("1 < 2 and 3 > 2", "1 < 2 and 3 > 2"),
    ],
)
def test_strip_tags(text: str, expected: str) -> None:
    assert strip_tags(text) == expected


def test_check_tags_fence_the_question_and_the_answer() -> None:
    assert (QUESTION_OPEN, QUESTION_CLOSE, ANSWER_OPEN, ANSWER_CLOSE) == (
        "<question>",
        "</question>",
        "<answer>",
        "</answer>",
    )
    assert CHECK_TAGS == (QUESTION_OPEN, QUESTION_CLOSE, ANSWER_OPEN, ANSWER_CLOSE)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("plain text", "plain text"),
        ("a<question>b</question>c<answer>d</answer>e", "abcde"),
        ("<ques<question>tion>", ""),
        ("</ans</answer>wer>", ""),
        ("<data>kept</data>", "<data>kept</data>"),
    ],
)
def test_strip_tags_with_check_tags(text: str, expected: str) -> None:
    assert strip_tags(text, CHECK_TAGS) == expected
