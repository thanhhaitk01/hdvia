from unittest.mock import patch
import password_recovery as r

def user(**overrides):
    return dict({"id": 5, "email": "qa@example.invalid", "status": "ACTIVE",
                 "role": "USER", "session_version": 1, "password_hash": "fixture"}, **overrides)

def test_recovery_token_is_scoped_and_invalidated_by_change():
    row = user()
    token = r.issue("fixture-secret", row)
    assert r.valid("fixture-secret", row, token)
    assert not r.valid("wrong-secret", row, token)
    assert not r.valid("fixture-secret", user(id=6), token)
    assert not r.valid("fixture-secret", user(session_version=2), token)
    assert not r.valid("fixture-secret", user(password_hash="changed"), token)
    assert not r.valid("fixture-secret", user(role="SUPER_ADMIN"), token)
    assert not r.valid("fixture-secret", user(status="DISABLED"), token)

def test_reset_expiry_and_disabled_delivery():
    with patch("itsdangerous.timed.TimestampSigner.get_timestamp", return_value=1000):
        token = r.issue("fixture-secret", user())
    with patch("itsdangerous.timed.TimestampSigner.get_timestamp", return_value=1901):
        assert not r.valid("fixture-secret", user(), token)
    with patch.dict("os.environ", {}, clear=True):
        assert not r.enabled()
        assert not r.deliver("qa@example.invalid", token)
