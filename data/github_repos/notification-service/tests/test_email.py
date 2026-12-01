import httpx
import pytest
import respx

from notifications.email import (
    MAILPOST_BASE_URL, EmailMessage, MailPostClient,
    PermanentSendError, TransientSendError,
)

MSG = EmailMessage(message_id="m-1", to="customer@example.com",
                   subject="Reset your password", html_body="<p>Hi</p>")


def make_client() -> MailPostClient:
    return MailPostClient(api_key="test-key",
                          client=httpx.Client(base_url=MAILPOST_BASE_URL))


@respx.mock
def test_send_success_returns_provider_id():
    route = respx.post(f"{MAILPOST_BASE_URL}/messages").mock(
        return_value=httpx.Response(202, json={"id": "mp-123"}))
    assert make_client().send(MSG) == "mp-123"
    assert route.calls[0].request.headers["Idempotency-Key"] == "m-1"


@respx.mock
@pytest.mark.parametrize("code", [429, 500, 503])
def test_retryable_status_raises_transient(code):
    respx.post(f"{MAILPOST_BASE_URL}/messages").mock(return_value=httpx.Response(code))
    with pytest.raises(TransientSendError):
        make_client().send(MSG)


@respx.mock
def test_bad_request_raises_permanent():
    respx.post(f"{MAILPOST_BASE_URL}/messages").mock(
        return_value=httpx.Response(400, text="invalid recipient"))
    with pytest.raises(PermanentSendError):
        make_client().send(MSG)
