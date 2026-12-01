import pytest

from llm_data_analyst.backend.delimiters import DATA_CLOSE, DATA_OPEN, strip_tags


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
