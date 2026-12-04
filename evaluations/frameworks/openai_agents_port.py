"""The agent on the OpenAI Agents SDK: one Agent with four function tools; the model runs the tool loop.

This is the SDK's idiomatic shape. Code does not choose the steps: the model decides which tool to call and when to
answer, within max_turns. Tracing to OpenAI's servers is turned off.
"""

from __future__ import annotations

from evaluations.frameworks.common import BENCH_BASE_URL, BENCH_MODEL, INSTRUCTIONS, MAX_STEPS, TOOL_DOCS, Toolbox


def run(question: str, access: dict, retriever) -> dict:
    from agents import Agent, OpenAIChatCompletionsModel, Runner, function_tool, set_tracing_disabled
    from openai import AsyncOpenAI

    set_tracing_disabled(True)
    box = Toolbox(retriever, access)

    @function_tool(description_override=TOOL_DOCS["search_policies"], strict_mode=False)
    def search_policies(query: str) -> str:
        return box.search_policies(query)

    @function_tool(description_override=TOOL_DOCS["search_project_docs"], strict_mode=False)
    def search_project_docs(query: str, project: str | None = None) -> str:
        return box.search_project_docs(query, project)

    @function_tool(description_override=TOOL_DOCS["search_code"], strict_mode=False)
    def search_code(query: str, project: str | None = None) -> str:
        return box.search_code(query, project)

    @function_tool(description_override=TOOL_DOCS["read_file"], strict_mode=False)
    def read_file(path: str) -> str:
        return box.read_file(path)

    model = OpenAIChatCompletionsModel(model=BENCH_MODEL,
                                       openai_client=AsyncOpenAI(base_url=BENCH_BASE_URL, api_key="local-dev",
                                                                 max_retries=0, timeout=150))
    agent = Agent(name="Knowledge agent", instructions=INSTRUCTIONS, model=model,
                  tools=[search_policies, search_project_docs, search_code, read_file])
    result = Runner.run_sync(agent, question, max_turns=MAX_STEPS + 1)
    usage = result.context_wrapper.usage
    return box.result(str(result.final_output)) | {
        "model_calls": usage.requests, "tokens_in": usage.input_tokens, "tokens_out": usage.output_tokens}
