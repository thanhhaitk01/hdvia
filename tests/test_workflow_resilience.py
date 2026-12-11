from unittest.mock import MagicMock
from urllib.error import HTTPError

import pytest

import workflow_resilience as wr


@pytest.fixture
def opener(monkeypatch):
    opener = MagicMock()
    monkeypatch.setattr(wr.urllib.request, "build_opener", lambda *_: opener)
    return opener


def test_missing_secret_is_degraded_without_network(opener):
    assert wr.call_json("", "", "/api/test", {})["ok"] is False
    opener.open.assert_not_called()


@pytest.mark.parametrize("code", [401, 403, 429, 503, 302])
def test_post_errors_do_not_retry(opener, code):
    opener.open.side_effect = HTTPError("https://example.invalid", code, "error", {}, None)
    result = wr.call_json("https://example.invalid", "fixture", "/api/test", {})
    assert result["ok"] is False
    assert result["http_status"] == code
    opener.open.assert_called_once()


def test_bounded_retry_requires_explicit_idempotency(opener, monkeypatch):
    sleep = MagicMock()
    monkeypatch.setattr(wr.time, "sleep", sleep)
    opener.open.side_effect = TimeoutError
    args = ("https://example.invalid", "fixture", "/api/test", {})
    assert wr.call_json(*args)["ok"] is False
    opener.open.assert_called_once()
    opener.open.reset_mock()
    assert wr.call_json(*args, idempotent=True, retries=1)["ok"] is False
    assert opener.open.call_count == 2
    sleep.assert_called_once_with(1)


@pytest.mark.parametrize("body,expected", [
    (b"not-json", False),
    (b"[]", False),
    (b'{"ok":false}', False),
    (b'{"ok":true}', True),
])
def test_http_200_requires_valid_semantic_payload(opener, body, expected):
    response = opener.open.return_value.__enter__.return_value
    response.status = 200
    response.read.return_value = body
    result = wr.call_json("https://example.invalid", "fixture", "/api/test", {})
    assert result["ok"] is expected
    assert result["status"] == ("SUCCESS" if expected else "DEGRADED")


@pytest.mark.parametrize("rows,expected", [
    ([{"days": 7}], True), ([{"days": 2}], False),
    ([{"error": "timeout"}], False), (None, False),
])
def test_weather_response_requires_complete_rows(rows, expected):
    assert wr.valid_weather_refresh({"count": 1, "updated": rows, "failed": 0}) is expected
