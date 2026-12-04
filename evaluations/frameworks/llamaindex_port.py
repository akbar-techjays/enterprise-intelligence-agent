"""The agent on LlamaIndex Workflows: the same code-driven pipeline, steps and events instead of a graph.

This port reuses the graph's own node functions (understand, permissions, retrieval, match, compare, verify,
recommend, answer, format), so it shows what moving the orchestration to another code-driven framework costs or
saves, with the agent's logic unchanged. The per-candidate comparisons fan out as events to a step with
num_workers=4 and are collected with ctx.collect_events, the LlamaIndex equivalent of LangGraph's Send + reducer.

Not ported: the lead-approval pause (it would need LlamaIndex's human-in-the-loop events plus our own store for the
serialised context) and chat memory. The LangGraph benchmark run does not use them either.
"""

import asyncio

from agent.graph import (
    route_after_answer,
    route_after_github,
    route_after_permissions,
    route_after_verify,
    traced,
)
from agent.nodes.access import check_permissions
from agent.nodes.analysis import (
    compare_candidate,
    generate_recommendation,
    human_review,
    make_compare_implementations,
    match_features,
    merge_comparisons,
    verify_evidence,
)
from agent.nodes.answer import compose_answer
from agent.nodes.response import ask_clarification, format_response
from agent.nodes.retrieval import make_retrieve_policies, make_retrieve_projects, make_search_github
from agent.nodes.understanding import classify_intent, understand_query

APPEND = {"trace", "errors", "review_history", "candidate_assessments"}  # LangGraph's reducers, by hand


def _merge(state: dict, update: dict) -> None:
    for k, v in (update or {}).items():
        state[k] = state.get(k, []) + v if k in APPEND else v


def build(retriever):
    from llama_index.core.workflow import Context, Event, StartEvent, StopEvent, Workflow, step

    nodes = {
        "understand_query": understand_query, "classify_intent": classify_intent,
        "check_permissions": check_permissions, "retrieve_policies": make_retrieve_policies(retriever),
        "retrieve_projects": make_retrieve_projects(retriever), "search_github": make_search_github(retriever),
        "match_features": match_features, "compare_implementations": make_compare_implementations(retriever),
        "merge_comparisons": merge_comparisons, "verify_evidence": verify_evidence,
        "generate_recommendation": generate_recommendation, "human_review": human_review,
        "compose_answer": compose_answer, "ask_clarification": ask_clarification, "format_response": format_response,
    }
    timed = {name: traced(name, fn) for name, fn in nodes.items()}
    timed_compare = traced("compare_candidate", compare_candidate)

    class CompareJob(Event):
        job: dict

    class CompareDone(Event):
        update: dict

    class Finish(Event):
        pass

    class Agent(Workflow):
        def __init__(self, state: dict, **kw):
            super().__init__(**kw)
            self.state, self.jobs = state, 0

        async def node(self, name: str) -> None:
            _merge(self.state, await asyncio.to_thread(timed[name], dict(self.state)))

        @step
        async def start(self, ctx: Context, ev: StartEvent) -> Finish | StopEvent | CompareJob | None:
            for name in ("understand_query", "classify_intent", "check_permissions"):
                await self.node(name)
            route = route_after_permissions(self.state)
            if route == "ask_clarification":
                await self.node("ask_clarification")
                return StopEvent(result=self.state)
            if route == "retrieve_policies":
                await self.node("retrieve_policies")
                return Finish()
            await self.node("retrieve_projects")
            await self.node("search_github")
            if route_after_github(self.state) != "match_features":
                return Finish()
            await self.node("match_features")
            await self.node("compare_implementations")
            jobs = self.state.get("comparison_jobs") or []
            if not jobs:
                return Finish()
            self.jobs = len(jobs)
            for job in jobs:
                ctx.send_event(CompareJob(job=job))
            return None

        @step(num_workers=4)
        async def compare(self, ev: CompareJob) -> CompareDone:
            return CompareDone(update=await asyncio.to_thread(timed_compare, ev.job))

        @step
        async def collect(self, ctx: Context, ev: CompareDone) -> Finish | None:
            done = ctx.collect_events(ev, [CompareDone] * self.jobs)
            if done is None:
                return None
            for d in done:
                _merge(self.state, d.update)
            await self.node("merge_comparisons")
            return Finish()

        @step
        async def finish(self, ev: Finish) -> StopEvent:
            await self.node("verify_evidence")
            route = route_after_verify(self.state)
            if route == "ask_clarification":
                await self.node("ask_clarification")
            elif route == "generate_recommendation":
                for name in ("generate_recommendation", "human_review", "format_response"):
                    await self.node(name)
            else:
                await self.node("compose_answer")
                await self.node(route_after_answer(self.state))
            return StopEvent(result=self.state)

    async def go(state: dict) -> dict:
        return await Agent(dict(state), timeout=600).run()  # built inside the event loop, as LlamaIndex requires

    def run(state: dict) -> dict:
        return asyncio.run(go(state))

    return run
