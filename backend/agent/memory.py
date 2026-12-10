"""Conversation memory: earlier turns of a chat, kept in the LangGraph store.

Each turn runs on its own thread (a reuse turn may pause there for days, waiting for a lead), so the
conversation is not one thread. Instead, `remember_turn` writes a short record of every turn to the store
under the chat's id, and `understand_query` reads the last few back to resolve a follow-up such as
"what about contractors?". The store is LangGraph's cross-thread memory: Postgres in the API, in memory for
the CLI and tests. Records are scoped to the organisation, the user and the chat, so one user never sees
another's turns, and they hold only what the user was already shown, plus the user's own rating of the answer
(`remember_feedback`, from the thumbs up / down in the UI).
"""

from __future__ import annotations

import logging
import re
import time

from agent.state import EnterpriseAgentState

log = logging.getLogger(__name__)

MAX_TURNS = 3  # earlier turns given to the model
ANSWER_CHARS = 500


def _label(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_@-]", "_", value)[:100]


def namespace(state: EnterpriseAgentState) -> tuple[str, ...] | None:
    conv = state.get("conversation_id")
    access = state.get("access") or {}
    if not conv or not access.get("user_id"):
        return None
    return ("conversations", _label(access.get("organization_id", "")), _label(access["user_id"]), _label(conv))


def _store():
    """The graph's store, or None (no store compiled in, or called outside a graph run)."""
    try:
        from langgraph.config import get_store

        return get_store()
    except Exception:  # noqa: BLE001
        return None


def load_history(state: EnterpriseAgentState) -> list[dict]:
    ns, store = namespace(state), _store()
    if ns is None or store is None:
        return []
    try:
        items = store.search(ns, limit=50)
    except Exception as exc:  # noqa: BLE001 - memory is a convenience; the question still gets answered
        log.warning("conversation memory unavailable: %s", exc)
        return []
    turns = sorted((i.value for i in items), key=lambda v: v.get("ts", 0))
    return turns[-MAX_TURNS:]


def remember_turn(state: EnterpriseAgentState) -> dict:
    """Save this turn for the chat's next question. Keyed by the run's thread, so a reuse turn that
    finishes after review overwrites its own record instead of adding a second one."""
    ns, store = namespace(state), _store()
    if ns is None or store is None:
        return {"trace": [{"node": "remember_turn", "saved": False}]}
    from langgraph.config import get_config

    thread = get_config().get("configurable", {}).get("thread_id") or "default"
    ents = state.get("entities", {})
    record = {
        "question": state.get("asked") or state.get("query", ""),
        "standalone": state.get("query", ""),
        "intent": state.get("intent"),
        "projects": ents.get("projects", []),
        "capabilities": ents.get("capabilities", []),
        "answer": (state.get("final_response") or "")[:ANSWER_CHARS],
        "ts": time.time(),
    }
    try:
        store.put(ns, _label(thread), record)
    except Exception as exc:  # noqa: BLE001
        log.warning("could not save the turn: %s", exc)
        return {"trace": [{"node": "remember_turn", "saved": False}]}
    return {"trace": [{"node": "remember_turn", "saved": True}]}


def remember_feedback(store, access: dict, conversation_id: str | None, thread_id: str, feedback: dict) -> bool:
    """Attach the user's rating to that turn's record, so the chat's next question is read with it
    ("the user said this answer was wrong: ..."). Called by the feedback API, outside a graph run."""
    ns = namespace({"conversation_id": conversation_id, "access": access})
    if ns is None or store is None:
        return False
    try:
        item = store.get(ns, _label(thread_id))
        if item is None:
            return False
        store.put(ns, _label(thread_id), {**item.value, "feedback": feedback})
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("could not save feedback to memory: %s", exc)
        return False


def make_store():
    """Postgres store in the API (survives restarts), in memory if Postgres is unreachable."""
    try:
        from langgraph.store.postgres import PostgresStore
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        from app.core.config import get_settings

        url = get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)
        pool = ConnectionPool(url, min_size=1, max_size=3, open=True,
                              kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
        store = PostgresStore(pool)
        store.setup()
        return store
    except Exception as exc:  # noqa: BLE001 - the API must still start
        log.warning("Postgres store unavailable (%s); conversation memory is kept in memory only", exc)
        from langgraph.store.memory import InMemoryStore

        return InMemoryStore()
