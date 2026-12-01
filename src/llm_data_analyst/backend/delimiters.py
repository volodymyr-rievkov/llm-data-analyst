"""Tags that fence untrusted table data in tool results, so a cell can never look like an instruction."""

DATA_OPEN = "<data>"
DATA_CLOSE = "</data>"

ALL_TAGS = (DATA_OPEN, DATA_CLOSE)

QUESTION_OPEN = "<question>"
QUESTION_CLOSE = "</question>"
ANSWER_OPEN = "<answer>"
ANSWER_CLOSE = "</answer>"
CHECK_TAGS = (QUESTION_OPEN, QUESTION_CLOSE, ANSWER_OPEN, ANSWER_CLOSE)


def strip_tags(text: str, tags: tuple[str, ...] = ALL_TAGS) -> str:
    """Remove every fence tag, repeating until none is left (so `<da<data>ta>` cannot rebuild one)."""
    previous = None
    while text != previous:
        previous = text
        for tag in tags:
            text = text.replace(tag, "")
    return text
