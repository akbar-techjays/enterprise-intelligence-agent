from notifications.auth import sign, verify_signature

KEYS = {"portal": "unit-test-secret"}


def test_valid_signature_accepted():
    body = b'{"channel":"email"}'
    assert verify_signature("portal", sign("unit-test-secret", body), body, KEYS)


def test_tampered_body_rejected():
    sig = sign("unit-test-secret", b"original")
    assert not verify_signature("portal", sig, b"tampered", KEYS)


def test_unknown_key_rejected():
    assert not verify_signature("unknown", "deadbeef", b"x", KEYS)
