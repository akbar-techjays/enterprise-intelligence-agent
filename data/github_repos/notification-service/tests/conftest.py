"""Shared pytest fixtures (test setup only)."""
import fakeredis
import pytest


@pytest.fixture
def r():
    """In-memory Redis so tests never touch a real server."""
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def job():
    return {"message_id": "m-1", "channel": "email", "to": "a@example.test", "attempt": 0}
