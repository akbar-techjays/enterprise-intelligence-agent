"""The agent on CrewAI: a two-agent crew, the framework's idiomatic role-based shape.

A Researcher agent has the four tools and gathers numbered sources; a Writer agent (no tools) writes the answer
from the researcher's notes. The process is sequential. Telemetry to CrewAI's servers is turned off before import.
"""

from __future__ import annotations

import os

from evaluations.frameworks.common import BENCH_BASE_URL, BENCH_MODEL, INSTRUCTIONS, MAX_STEPS, TOOL_DOCS, Toolbox

os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("CREWAI_DISABLE_TRACKING", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")


def run(question: str, access: dict, retriever) -> dict:
    from crewai import LLM, Agent, Crew, Process, Task
    from crewai.tools import tool

    box = Toolbox(retriever, access)

    @tool("search_policies")
    def search_policies(query: str) -> str:
        """Search company policies: leave, work from home, expenses, security."""
        return box.search_policies(query)

    @tool("search_project_docs")
    def search_project_docs(query: str, project: str = "") -> str:
        """Search project documents: PRDs, architecture docs, ADRs and system cards. Optional project slug."""
        return box.search_project_docs(query, project or None)

    @tool("search_code")
    def search_code(query: str, project: str = "") -> str:
        """Search code and tests in the project repositories. Optional project slug such as project-a."""
        return box.search_code(query, project or None)

    @tool("read_file")
    def read_file(path: str) -> str:
        """Read the first chunks of one file found by an earlier search (a path shown in a result)."""
        return box.read_file(path)

    assert set(TOOL_DOCS) == {"search_policies", "search_project_docs", "search_code", "read_file"}
    llm = LLM(model=f"openai/{BENCH_MODEL}", base_url=BENCH_BASE_URL, api_key="local-dev", timeout=150,
              context_window_size=200_000)  # Sonnet's window; CrewAI otherwise assumes 8k and trims
    researcher = Agent(role="Researcher", goal="Find the sources that answer the employee's question",
                       backstory=INSTRUCTIONS, tools=[search_policies, search_project_docs, search_code, read_file],
                       llm=llm, max_iter=MAX_STEPS, allow_delegation=False, verbose=False)
    writer = Agent(role="Writer", goal="Answer the employee's question from the researcher's sources only",
                   backstory=INSTRUCTIONS, llm=llm, allow_delegation=False, verbose=False)
    research = Task(description=f"Question: {question}\nSearch for the sources that answer it. Report what each "
                                "relevant source says, with its id such as [S1].",
                    expected_output="Notes: facts with source ids, or a statement that nothing relevant was found.",
                    agent=researcher)
    answer = Task(description=f"Question: {question}\nWrite the answer from the researcher's notes. Cite source ids "
                              "such as [S1] for every claim. If the notes do not answer it, say so.",
                  expected_output="The answer with [S#] citations.", agent=writer, context=[research])
    crew = Crew(agents=[researcher, writer], tasks=[research, answer], process=Process.sequential, verbose=False)
    out = crew.kickoff()
    m = crew.usage_metrics
    return box.result(str(out.raw)) | {"model_calls": getattr(m, "successful_requests", 0) or 0,
                                       "tokens_in": getattr(m, "prompt_tokens", 0) or 0,
                                       "tokens_out": getattr(m, "completion_tokens", 0) or 0}
