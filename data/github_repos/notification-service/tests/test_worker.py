import json

import fakeredis

from notifications.email import PermanentSendError, TransientSendError
from notifications.retry import DEAD_KEY, MAX_RETRIES, PENDING_KEY, RETRY_KEY
from notifications.tracking import DeliveryTracker, Status
from notifications.worker import drain, process_one


class FakeSender:
    def __init__(self, error: Exception | None = None):
        self.error, self.sent = error, []

    def send(self, msg) -> str:
        if self.error:
            raise self.error
        self.sent.append(msg)
        return "provider-1"


def setup(job_overrides: dict | None = None):
    r, tracker = fakeredis.FakeRedis(), DeliveryTracker()
    job = {"message_id": "m-1", "channel": "email", "to": "a@example.test",
           "subject": "Hi", "body": "<p>Hi</p>", "attempt": 0, **(job_overrides or {})}
    tracker.record("m-1", Status.QUEUED)
    r.rpush(PENDING_KEY, json.dumps(job))
    return r, tracker


def test_success_records_sent():
    r, tracker = setup()
    sender = FakeSender()
    assert drain(r, tracker, {"email": sender}) == 1
    assert tracker.status("m-1") is Status.SENT
    assert sender.sent[0].to == "a@example.test"


def test_transient_failure_schedules_retry_and_stays_queued():
    r, tracker = setup()
    process_one(r, tracker, {"email": FakeSender(TransientSendError("503"))}, now=0)
    assert r.zcard(RETRY_KEY) == 1
    assert tracker.status("m-1") is Status.QUEUED


def test_exhausted_retries_record_failed():
    r, tracker = setup({"attempt": MAX_RETRIES})
    process_one(r, tracker, {"email": FakeSender(TransientSendError("503"))}, now=0)
    assert r.llen(DEAD_KEY) == 1
    assert tracker.status("m-1") is Status.FAILED


def test_permanent_failure_records_failed():
    r, tracker = setup()
    process_one(r, tracker, {"email": FakeSender(PermanentSendError("400"))})
    assert tracker.status("m-1") is Status.FAILED


def test_empty_queue_returns_false():
    assert not process_one(fakeredis.FakeRedis(), DeliveryTracker(), {})
