import json

import fakeredis
import pytest
from fastapi.testclient import TestClient

import notifications.api as api
from notifications.auth import sign
from notifications.templates import TemplateStore
from notifications.tracking import DeliveryTracker, Status
from notifications.worker import drain

SECRET = "api-test-secret"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_KEYS_JSON", json.dumps({"portal": SECRET}))
    monkeypatch.setenv("NOTIFY_RUN_WORKER", "0")
    monkeypatch.setattr(api, "queue", fakeredis.FakeRedis())
    monkeypatch.setattr(api, "tracker", DeliveryTracker())
    monkeypatch.setattr(api, "store", TemplateStore())
    api.store.publish("order_shipped", "email", "Order {{ order_id }} shipped.", "Shipped")
    with TestClient(api.app) as c:
        yield c


def signed(body: bytes) -> dict:
    return {"X-API-Key-Id": "portal", "X-Signature": sign(SECRET, body),
            "content-type": "application/json"}


def queue_one(client) -> str:
    body = json.dumps({"channel": "email", "to": "c@example.test",
                       "template": "order_shipped", "variables": {"order_id": "42"}}).encode()
    r = client.post("/v1/notifications", content=body, headers=signed(body))
    assert r.status_code == 202
    return r.json()["message_id"]


class OkSender:
    def send(self, msg) -> str:
        return "provider-1"


def webhook(client, mid: str, event: str = "delivered"):
    return client.post("/v1/webhooks/mailpost", json={"event": event, "metadata": {"message_id": mid}})


def test_delivered_after_sent_is_applied(client):
    mid = queue_one(client)
    assert drain(api.queue, api.tracker, {"email": OkSender()}) == 1
    assert api.tracker.status(mid) is Status.SENT
    assert webhook(client, mid).status_code == 204
    assert api.tracker.status(mid) is Status.DELIVERED


def test_repeated_webhook_is_idempotent(client):
    mid = queue_one(client)
    drain(api.queue, api.tracker, {"email": OkSender()})
    assert webhook(client, mid).status_code == 204
    assert webhook(client, mid).status_code == 204


def test_delivered_before_sent_returns_409_not_500(client):
    mid = queue_one(client)
    r = webhook(client, mid)
    assert r.status_code == 409
    assert api.tracker.status(mid) is Status.QUEUED


def test_webhook_for_unknown_message_returns_404_and_records_nothing(client):
    assert webhook(client, "never-queued").status_code == 404
    assert api.tracker.status("never-queued") is None


def test_webhook_without_message_id_returns_400(client):
    r = client.post("/v1/webhooks/mailpost", json={"event": "delivered"})
    assert r.status_code == 400


def test_unmapped_webhook_event_is_ignored(client):
    assert client.post("/v1/webhooks/mailpost", json={"event": "opened"}).status_code == 204


def test_unknown_template_returns_404(client):
    body = json.dumps({"channel": "email", "to": "c@example.test", "template": "nope"}).encode()
    assert client.post("/v1/notifications", content=body, headers=signed(body)).status_code == 404
