"""Exponential-backoff retry scheduling backed by Redis (see ADR-001).

Pending jobs:  LIST  notifications:pending
Retries:       ZSET  notifications:retry  (score = next attempt epoch seconds)
Dead letters:  LIST  notifications:dead
"""
from __future__ import annotations

import json
import random
import time

import redis

MAX_RETRIES = 5          # raised from 3 in v2.1.0 (see CHANGELOG)
BASE_DELAY_SECONDS = 2.0
MAX_DELAY_SECONDS = 300.0
JITTER_RATIO = 0.2

PENDING_KEY = "notifications:pending"
RETRY_KEY = "notifications:retry"
DEAD_KEY = "notifications:dead"


def backoff_delay(attempt: int, rng: random.Random | None = None) -> float:
    """Delay before retry number ``attempt`` (0-based), with +/-20% jitter."""
    rng = rng or random
    delay = min(BASE_DELAY_SECONDS * (2 ** attempt), MAX_DELAY_SECONDS)
    jitter = delay * JITTER_RATIO
    return max(0.0, delay + rng.uniform(-jitter, jitter))


def schedule_retry(r: redis.Redis, job: dict, now: float | None = None) -> bool:
    """Schedule a retry. Returns False (and dead-letters the job) when exhausted."""
    now = time.time() if now is None else now
    attempt = job.get("attempt", 0)
    if attempt >= MAX_RETRIES:
        r.rpush(DEAD_KEY, json.dumps(job))
        return False
    job = {**job, "attempt": attempt + 1}
    r.zadd(RETRY_KEY, {json.dumps(job): now + backoff_delay(attempt)})
    return True


def promote_due_retries(r: redis.Redis, now: float | None = None) -> int:
    """Move retries whose time has come back onto the pending list."""
    now = time.time() if now is None else now
    due = r.zrangebyscore(RETRY_KEY, 0, now)
    for raw in due:
        if r.zrem(RETRY_KEY, raw):
            r.rpush(PENDING_KEY, raw)
    return len(due)
