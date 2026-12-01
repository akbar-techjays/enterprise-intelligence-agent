import json
import random

import fakeredis

from notifications.retry import (
    DEAD_KEY, MAX_RETRIES, PENDING_KEY, RETRY_KEY,
    backoff_delay, promote_due_retries, schedule_retry,
)


def test_max_retries_is_five():
    assert MAX_RETRIES == 5


def test_backoff_grows_exponentially_and_is_capped():
    rng = random.Random(0)
    delays = [backoff_delay(a, rng) for a in range(10)]
    assert 1.6 <= delays[0] <= 2.4          # 2s +/- 20%
    assert 12.8 <= delays[3] <= 19.2        # 16s +/- 20%
    assert all(d <= 300 * 1.2 for d in delays)


def test_schedule_retry_increments_attempt():
    r = fakeredis.FakeRedis()
    assert schedule_retry(r, {"message_id": "m1", "attempt": 0}, now=1000.0)
    (raw, score), = r.zrange(RETRY_KEY, 0, -1, withscores=True)
    assert json.loads(raw)["attempt"] == 1
    assert score > 1000.0


def test_exhausted_job_goes_to_dead_letter():
    r = fakeredis.FakeRedis()
    assert not schedule_retry(r, {"message_id": "m2", "attempt": MAX_RETRIES}, now=0)
    assert r.llen(DEAD_KEY) == 1
    assert r.zcard(RETRY_KEY) == 0


def test_promote_due_retries_moves_to_pending():
    r = fakeredis.FakeRedis()
    r.zadd(RETRY_KEY, {json.dumps({"message_id": "m3"}): 50})
    assert promote_due_retries(r, now=100) == 1
    assert r.llen(PENDING_KEY) == 1
