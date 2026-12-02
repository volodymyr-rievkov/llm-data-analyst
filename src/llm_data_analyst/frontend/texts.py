"""All user-facing text of the page."""

PAGE_TITLE = "LLM Data Analyst"
TITLE = "# LLM Data Analyst"
DESCRIPTION = (
    "Upload a CSV file and ask questions about it in plain language, in any language. "
    "The agent answers by calling fixed analysis tools on your table and can draw charts; it never runs code. "
    "Your Groq API key is sent with each question and is never stored. "
    "Reloading the page brings your dataset back while the server still holds it, but starts a new chat."
)
KEY_LABEL = "Groq API key"
KEY_URL = "https://console.groq.com/keys"
KEY_INFO = f"Don't have one? [Get a free key]({KEY_URL})."  # Gradio renders `info` as Markdown
SAMPLE_BUTTON = "Load sample data"
PREVIEW_LABEL = "First rows"
CHAT_LABEL = "Chat"
QUESTION_LABEL = "Your question"
QUESTION_PLACEHOLDER = "For example: How many orders came from each city?"
SEND_BUTTON = "Send"
CLEAR_BUTTON = "Clear chat"
EXAMPLE_QUESTIONS = [
    ["How many orders came from each city?"],
    ["What share of orders was returned in each city?"],
    ["Show a bar chart of the number of orders per category, split by payment method."],
    ["Draw a line chart of the total quantity sold per month."],
    ["Чи є незвичайні значення в кількості товару (quantity)?"],
]

TOOL_TITLE = "🔧 {tool}"
TOOL_ERROR_TITLE = "⚠️ {tool} (error)"
TOOL_BODY = "```json\n{args}\n```\n{summary}"

ERROR_TITLE = "Error"

MSG_ENTER_KEY = "Enter your Groq API key first."
MSG_CHECK_KEY = "Check your Groq API key."
MSG_NO_DATASET = "Upload a CSV file or load the sample data first."
MSG_EMPTY_QUESTION = "Enter a question first."
MSG_NOT_CSV = "Please upload a .csv file."
MSG_FILE_TOO_LARGE = "The file is too large. Use a smaller CSV."
MSG_INVALID_CSV = "The file could not be read as a CSV table."
MSG_DATASET_EXPIRED = "Your data session expired. Upload the file again."
MSG_TOO_LONG = "The question is too long. Shorten it and try again."
MSG_RATE_LIMITED = "Groq rate limit reached. Wait a minute and try again."
MSG_RATE_LIMITED_WAIT = "Groq rate limit reached. Wait {seconds} s and try again."
MSG_PROVIDER_ERROR = "Groq had a problem. Try again."
MSG_PROVIDER_TIMEOUT = "Groq took too long to answer. Try again."
MSG_AGENT_TIMEOUT = "The analysis took too long. Try a simpler question."
MSG_GENERIC = "Something went wrong. Please try again."

ERROR_MESSAGES = {
    "missing_api_key": MSG_CHECK_KEY,
    "invalid_api_key": MSG_CHECK_KEY,
    "file_too_large": MSG_FILE_TOO_LARGE,
    "invalid_csv": MSG_INVALID_CSV,
    "dataset_not_found": MSG_DATASET_EXPIRED,
    "message_too_long": MSG_TOO_LONG,
    "rate_limited": MSG_RATE_LIMITED,
    "provider_error": MSG_PROVIDER_ERROR,
    "provider_timeout": MSG_PROVIDER_TIMEOUT,
    "agent_timeout": MSG_AGENT_TIMEOUT,
}


def upload_label(max_bytes: int) -> str:
    return f"CSV file (up to {max_bytes / 1_000_000:g} MB)"


def dataset_summary(rows: int, columns: list[tuple[str, str]]) -> str:
    """`columns` holds (name, kind) pairs."""
    row_word = "row" if rows == 1 else "rows"
    column_word = "column" if len(columns) == 1 else "columns"
    listed = ", ".join(f"{name} ({kind})" for name, kind in columns)
    return f"**{rows} {row_word}, {len(columns)} {column_word}**\n\nColumns: {listed}"
