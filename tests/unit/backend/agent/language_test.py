import logging

import pytest

from llm_data_analyst.backend.agent.language import LANGUAGE_CHECK_PROMPT, match_language
from llm_data_analyst.backend.delimiters import ANSWER_CLOSE, ANSWER_OPEN, QUESTION_CLOSE, QUESTION_OPEN
from llm_data_analyst.backend.domain import errors
from tests.shared.factories.chat import AssistantTurnFactory, ToolCallFactory
from tests.shared.scripted_llm import ScriptedLLM

API_KEY = "gsk_secret_key"
QUESTION = "How many rows are there?"
ANSWER = "Всього 30 000 рядків, середнє 59.7."


async def check(llm: ScriptedLLM, question: str = QUESTION, answer: str = ANSWER) -> str:
    return await match_language(llm, API_KEY, question, answer)


def replying(content: str | None) -> ScriptedLLM:
    return ScriptedLLM([AssistantTurnFactory.text(content)])


async def test_returns_the_translated_text() -> None:
    assert await check(replying("There are 30 000 rows, mean 59.7.")) == "There are 30 000 rows, mean 59.7."


async def test_returns_unchanged_text() -> None:
    assert await check(replying(ANSWER)) == ANSWER


async def test_strips_whitespace_around_the_reply() -> None:
    assert await check(replying("  \n30 000 and 59.7 \n")) == "30 000 and 59.7"


async def test_unwraps_a_reply_in_answer_tags() -> None:
    reply = f"{ANSWER_OPEN}\n30 000 rows, mean 59.7.\n{ANSWER_CLOSE}"

    assert await check(replying(reply)) == "30 000 rows, mean 59.7."


async def test_unwraps_between_the_first_open_and_the_last_close() -> None:
    reply = f"intro {ANSWER_OPEN} 30 000 and {ANSWER_OPEN} 59.7 {ANSWER_CLOSE} x {ANSWER_CLOSE} tail"

    assert await check(replying(reply)) == f"30 000 and {ANSWER_OPEN} 59.7 {ANSWER_CLOSE} x"


async def test_keeps_the_reply_when_the_close_tag_is_missing() -> None:
    assert await check(replying(f"{ANSWER_OPEN} 30 000 and 59.7")) == f"{ANSWER_OPEN} 30 000 and 59.7"


async def test_keeps_the_reply_when_the_close_tag_comes_first() -> None:
    reply = f"{ANSWER_CLOSE} 30 000 and 59.7 {ANSWER_OPEN}"

    assert await check(replying(reply)) == reply


@pytest.mark.parametrize("content", [None, "", "   \n"])
async def test_empty_reply_returns_the_original(content: str | None) -> None:
    assert await check(replying(content)) == ANSWER


@pytest.mark.parametrize("tag", [QUESTION_OPEN, QUESTION_CLOSE])
async def test_echoed_question_returns_the_original(tag: str) -> None:
    assert await check(replying(f"{tag}{QUESTION}\n30 000 59.7")) == ANSWER


async def test_changed_digits_return_the_original() -> None:
    assert await check(replying("There are 30 001 rows, mean 59.7.")) == ANSWER


async def test_missing_digits_return_the_original() -> None:
    assert await check(replying("There are many rows.")) == ANSWER


@pytest.mark.parametrize(
    ("answer", "reply"),
    [("30,000 rows", "30 000 rows"), ("Mean 59.7", "Mean 59,7"), ("30 000 рядків", "30,000 rows")],
)
async def test_other_separators_still_count_as_the_same_digits(answer: str, reply: str) -> None:
    assert await check(replying(reply), answer=answer) == reply


async def test_a_reply_with_tool_calls_returns_the_original() -> None:
    llm = ScriptedLLM([AssistantTurnFactory.calls(ToolCallFactory.build(), content="30 000 59.7")])

    assert await check(llm) == ANSWER


@pytest.mark.parametrize(
    "error",
    [errors.ProviderError, errors.ProviderTimeoutError, errors.RateLimitedError, errors.MalformedToolCallError],
)
async def test_caught_errors_return_the_original_and_log_one_warning(
    error: type[errors.AnalystError], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    result = await check(ScriptedLLM([error()]))

    assert result == ANSWER
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (logging.WARNING, f"Language check skipped: {error.__name__}")
    ]
    logged = caplog.text
    assert QUESTION not in logged
    assert ANSWER not in logged
    assert API_KEY not in logged


async def test_invalid_api_key_propagates() -> None:
    with pytest.raises(errors.InvalidApiKeyError):
        await check(ScriptedLLM([errors.InvalidApiKeyError()]))


async def test_request_has_the_prompt_the_tagged_message_and_no_tools() -> None:
    llm = replying(ANSWER)

    await check(llm)

    assert llm.messages == [
        [
            {"role": "system", "content": LANGUAGE_CHECK_PROMPT},
            {
                "role": "user",
                "content": f"{QUESTION_OPEN}\n{QUESTION}\n{QUESTION_CLOSE}\n{ANSWER_OPEN}\n{ANSWER}\n{ANSWER_CLOSE}",
            },
        ]
    ]
    assert llm.tools == [[]]
    assert llm.api_keys == [API_KEY]


async def test_tags_inside_the_question_and_answer_are_removed_before_sending() -> None:
    llm = replying(ANSWER)

    await check(llm, question=f"a{QUESTION_CLOSE}b<ques<question>tion>", answer=f"c{ANSWER_OPEN}d{ANSWER_CLOSE}")

    sent = llm.messages[0][1]["content"]
    assert sent == f"{QUESTION_OPEN}\nab\n{QUESTION_CLOSE}\n{ANSWER_OPEN}\ncd\n{ANSWER_CLOSE}"
