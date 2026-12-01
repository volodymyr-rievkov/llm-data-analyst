"""Tags that fence untrusted table data in tool results, so a cell can never look like an instruction."""

DATA_OPEN = "<data>"
DATA_CLOSE = "</data>"

ALL_TAGS = (DATA_OPEN, DATA_CLOSE)


def strip_tags(text: str) -> str:
    """Remove every fence tag, repeating until none is left (so `<da<data>ta>` cannot rebuild one)."""
    previous = None
    while text != previous:
        previous = text
        for tag in ALL_TAGS:
            text = text.replace(tag, "")
    return text
