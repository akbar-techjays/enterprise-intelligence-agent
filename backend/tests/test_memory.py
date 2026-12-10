"""Conversation memory: a follow-up question is read in the light of the chat's earlier turns (LangGraph store)."""

import os
from pathlib import Path

import pytest

os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from agent.graph import build_graph
from agent.tools.local_retriever import LocalRetriever
from app.core.auth import DEV_USERS

DATA = Path(__file__).resolve().parents[2] / "data"
ENGINEER, HR_DEV = DEV_USERS["engineer@northwind.example"], DEV_USERS["hr.dev@northwind.example"]


@pytest.fixture(scope="module")
def local():
    return LocalRetriever(DATA)


@pytest.fixture
def graph(local):
    return build_graph(local, checkpointer=InMemorySaver(), store=InMemoryStore())


def ask(graph, question, conv="chat-1", access=ENGINEER, thread=None, project=None):
    cfg = {"configurable": {"thread_id": thread or f"{conv}-{question[:20]}"}}
    return graph.invoke({"query": question, "access": access, "requested_project": project,
                         "conversation_id": conv, "trace": []}, cfg)


def test_follow_up_uses_the_earlier_turn(graph):
    ask(graph, "Show me the retry code in the notification service")
    out = ask(graph, "and is it different for SMS?")
    assert out["asked"] == "and is it different for SMS?"
    assert out["query"].startswith("Show me the retry code in the notification service")
    assert out["intent"] == "TECHNICAL_KNOWLEDGE"
    assert any("notification-service" in c["path"] for c in out["citations"])
    step = next(t for t in out["trace"] if t["node"] == "understand_query")
    assert step["node"] == "understand_query" and step["follow_up"] and step["earlier_turns"] == 1


def test_follow_up_keeps_the_project(graph):
    ask(graph, "Show me the retry code in the notification service")
    out = ask(graph, "is it tested?")
    assert out["entities"]["projects"] == ["project-a"]


def test_without_history_the_same_words_stand_alone(graph):
    out = ask(graph, "and is it different for SMS?", conv="fresh-chat")
    assert "asked" not in out and out["history"] == []


def test_memory_is_per_user_and_per_chat(graph):
    ask(graph, "Show me the retry code in the notification service", conv="shared-id")
    other_user = ask(graph, "and is it different for SMS?", conv="shared-id", access=HR_DEV)
    assert other_user["history"] == []
    other_chat = ask(graph, "and is it different for SMS?", conv="another-chat")
    assert other_chat["history"] == []


def test_a_paused_reuse_turn_does_not_block_the_chat(graph):
    """Each turn has its own thread: the reuse turn waits for its lead while the chat goes on, and the
    review still resumes on its own thread afterwards."""
    reuse = ask(graph, "Have we built email retries before, and can we reuse it?", thread="reuse-1",
                project="project-b")
    assert reuse["review_status"] == "pending"
    assert graph.get_state({"configurable": {"thread_id": "reuse-1"}}).next == ("await_review",)
    nxt = ask(graph, "Show me the retry code in the notification service", thread="code-1")
    assert nxt["intent"] == "TECHNICAL_KNOWLEDGE" and len(nxt["history"]) == 1
    done = graph.invoke(Command(resume={"decision": "approved", "reason": "ok", "reviewer": "Lead B"}),
                        {"configurable": {"thread_id": "reuse-1"}})
    assert done["review_status"] == "approved"
    later = ask(graph, "anything else?", thread="later-1")
    assert len(later["history"]) == 2  # the reuse turn was saved once, not once per format_response
