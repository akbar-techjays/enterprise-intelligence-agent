"""LangGraph checkpointer: saves each run's state so a reuse review can pause and resume later.

Postgres (the same database) so a paused run survives an API restart. If Postgres is unreachable the API
falls back to memory: reviews still work, but a restart loses runs that are waiting.
"""

from __future__ import annotations

import logging

from app.core.config import get_settings

log = logging.getLogger(__name__)


def make_checkpointer():
    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        url = get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)
        pool = ConnectionPool(url, min_size=1, max_size=5, open=True,
                              kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
        saver = PostgresSaver(pool)
        saver.setup()  # creates the checkpoint tables once
        return saver
    except Exception as exc:  # noqa: BLE001 - the API must still start
        log.warning("Postgres checkpointer unavailable (%s); paused reviews are kept in memory only", exc)
        from langgraph.checkpoint.memory import InMemorySaver

        return InMemorySaver()
