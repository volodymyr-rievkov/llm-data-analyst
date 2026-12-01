from llm_data_analyst.backend.agent.loop import run_agent
from llm_data_analyst.backend.domain.models import AgentResult, ToolContext
from tests.shared.factories.chat import AssistantTurnFactory, ChatMessageFactory, ToolCallFactory
from tests.shared.png import png_size
from tests.shared.scripted_llm import ScriptedLLM


async def ask(sales_context: ToolContext, llm: ScriptedLLM) -> AgentResult:
    conversation = [ChatMessageFactory.build(content="Total quantity by region?")]
    return await run_agent(llm, "test-key", sales_context.df, conversation, sales_context.settings)


async def test_real_tool_numbers_reach_the_model_and_the_step_is_recorded(sales_context: ToolContext) -> None:
    args = {"group_by": ["Регіон"], "metric": "Кількість"}
    call = ToolCallFactory.build("aggregate", args)
    llm = ScriptedLLM([AssistantTurnFactory.calls(call), AssistantTurnFactory.text("Львів leads with 30.")])

    result = await ask(sales_context, llm)

    assert "Львів,30" in llm.messages[1][-1]["content"].splitlines()
    assert [(s.tool, s.args, s.is_error) for s in result.steps] == [("aggregate", args, False)]
    assert result.answer == "Львів leads with 30."


async def test_a_chart_tool_call_returns_a_real_png(sales_context: ToolContext) -> None:
    call = ToolCallFactory.build("make_chart", {"kind": "bar", "x": "Регіон", "y": "Кількість"})
    llm = ScriptedLLM([AssistantTurnFactory.calls(call), AssistantTurnFactory.text("Here it is.")])

    result = await ask(sales_context, llm)

    assert [(c.id, png_size(c.png)) for c in result.charts] == [(1, (800, 500))]


async def test_a_wrong_column_error_lets_the_model_retry_with_a_real_one(sales_context: ToolContext) -> None:
    wrong = ToolCallFactory.build("describe_column", {"column": "Немає"}, id="w")
    right = ToolCallFactory.build("describe_column", {"column": "Ціна"}, id="r")
    llm = ScriptedLLM(
        [AssistantTurnFactory.calls(wrong), AssistantTurnFactory.calls(right), AssistantTurnFactory.text("ok")]
    )

    result = await ask(sales_context, llm)

    assert "Регіон" in llm.messages[1][-1]["content"]
    assert [s.is_error for s in result.steps] == [True, False]
    assert "mean: 65.25" in llm.messages[2][-1]["content"].splitlines()
