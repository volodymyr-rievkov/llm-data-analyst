import pytest

from llm_data_analyst.backend.agent.messages import clean_conversation
from llm_data_analyst.backend.domain.errors import InvalidMessagesError, MessageTooLongError
from llm_data_analyst.backend.domain.models import ChatMessage
from tests.shared.factories.config import SettingsFactory


def user(text: str) -> ChatMessage:
    return ChatMessage(role="user", content=text)


def assistant(text: str) -> ChatMessage:
    return ChatMessage(role="assistant", content=text)


def test_single_user_message_is_kept() -> None:
    settings = SettingsFactory.build()
    message = user("hello")

    assert clean_conversation([message], settings) == [message]


def test_empty_list_is_rejected() -> None:
    with pytest.raises(InvalidMessagesError):
        clean_conversation([], SettingsFactory.build())


def test_last_message_from_assistant_is_rejected() -> None:
    with pytest.raises(InvalidMessagesError):
        clean_conversation([user("q"), assistant("a")], SettingsFactory.build())


@pytest.mark.parametrize(("extra", "fails"), [(-1, False), (0, False), (1, True)])
def test_length_cap_is_inclusive(extra: int, fails: bool) -> None:
    settings = SettingsFactory.build(max_message_chars=10)
    messages = [user("x" * (10 + extra))]

    if fails:
        with pytest.raises(MessageTooLongError):
            clean_conversation(messages, settings)
    else:
        assert clean_conversation(messages, settings) == messages


def test_long_earlier_assistant_message_is_cut_not_rejected() -> None:
    settings = SettingsFactory.build(max_message_chars=10)
    long_text = "abcdefghij" + "x" * 50

    result = clean_conversation([user("q"), assistant(long_text), user("q2")], settings)

    assert result == [user("q"), assistant("abcdefghij"), user("q2")]


def test_long_earlier_user_message_is_cut_not_rejected() -> None:
    settings = SettingsFactory.build(max_message_chars=10)
    long_text = "0123456789" + "y" * 5

    result = clean_conversation([user(long_text), assistant("a"), user("q")], settings)

    assert result == [user("0123456789"), assistant("a"), user("q")]


def test_earlier_message_of_exactly_the_cap_is_unchanged() -> None:
    settings = SettingsFactory.build(max_message_chars=10)
    messages = [user("x" * 10), assistant("a"), user("q")]

    assert clean_conversation(messages, settings) == messages


def test_last_message_is_never_cut() -> None:
    settings = SettingsFactory.build(max_message_chars=10)
    last = user("z" * 10)

    assert clean_conversation([user("q"), assistant("a"), last], settings)[-1] == last


def test_long_message_outside_the_kept_window_is_dropped() -> None:
    settings = SettingsFactory.build(max_message_chars=10, history_messages=1)

    assert clean_conversation([user("x" * 11), assistant("a" * 99), user("q")], settings) == [user("q")]


def test_original_list_and_messages_are_not_modified() -> None:
    settings = SettingsFactory.build(max_message_chars=10)
    messages = [user("q"), assistant("x" * 50), user("q2")]
    snapshot = list(messages)

    clean_conversation(messages, settings)

    assert messages == snapshot
    assert messages[1].content == "x" * 50


def test_invalid_conversation_is_reported_before_a_long_message() -> None:
    settings = SettingsFactory.build(max_message_chars=10)

    with pytest.raises(InvalidMessagesError):
        clean_conversation([user("q"), assistant("x" * 11)], settings)


def test_empty_list_is_reported_before_length() -> None:
    with pytest.raises(InvalidMessagesError):
        clean_conversation([], SettingsFactory.build(max_message_chars=1))


def test_history_keeps_only_the_last_messages() -> None:
    settings = SettingsFactory.build(history_messages=3)
    messages = [user("1"), assistant("2"), user("3"), assistant("4"), user("5")]

    assert clean_conversation(messages, settings) == messages[2:]


def test_history_shorter_than_the_limit_is_kept_whole() -> None:
    settings = SettingsFactory.build(history_messages=10)
    messages = [user("1"), assistant("2"), user("3")]

    assert clean_conversation(messages, settings) == messages


def test_history_of_exactly_the_limit_is_kept_whole() -> None:
    settings = SettingsFactory.build(history_messages=3)
    messages = [user("1"), assistant("2"), user("3")]

    assert clean_conversation(messages, settings) == messages


def test_first_kept_assistant_message_is_dropped() -> None:
    settings = SettingsFactory.build(history_messages=4)
    messages = [user("1"), assistant("2"), user("3"), assistant("4"), user("5")]

    assert clean_conversation(messages, settings) == messages[2:]


def test_limit_of_one_keeps_only_the_last_user_message() -> None:
    settings = SettingsFactory.build(history_messages=1)

    assert clean_conversation([user("1"), assistant("2"), user("3")], settings) == [user("3")]


def test_result_is_a_new_list() -> None:
    messages = [user("q")]

    assert clean_conversation(messages, SettingsFactory.build()) is not messages
