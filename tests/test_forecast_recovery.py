from unittest.mock import Mock
import pytest
import forecast_recovery as recovery
from provider_budget import provider_budget, remaining

TIMEOUT = {'ok': False, 'failure_class': 'TIMEOUT', 'status_code': None, 'attempts': 1}
LIVE = {'ok': True, 'attempts': 1, 'data': {'daily': {'time': ['2026-12-13']}}}


def test_same_scope_timeout_recovers_without_mutating_provider_payload(monkeypatch):
    budgets = []
    def fetch(*args):
        budgets.append(remaining())
        assert args == (15.88, 108.33, 7)
        return TIMEOUT if len(budgets) == 1 else LIVE
    wait = Mock()
    monkeypatch.setattr(recovery.time, 'sleep', wait)
    out = recovery.fetch_forecast(fetch, 15.88, 108.33, 7)
    assert out['ok'] is True and out['attempts'] == 2
    assert out['timeout_recovery'] == 'RECOVERED' and out['data'] == LIVE['data']
    assert 0 < budgets[0] <= 9 and 0 < budgets[1] <= 2.5
    wait.assert_called_once_with(0.25)
    assert 'timeout_recovery' not in LIVE and remaining() is None


@pytest.mark.parametrize('failure', [
    {'ok': False, 'failure_class': 'RATE_LIMIT', 'status_code': 429, 'attempts': 1},
    {'ok': False, 'failure_class': 'RATE_LIMIT_COOLDOWN', 'attempts': 0},
    {'ok': False, 'failure_class': 'HTTP_ERROR', 'status_code': 503, 'attempts': 1},
    {'ok': False, 'failure_class': 'WEATHER_QUEUE_TIMEOUT', 'attempts': 0},
    {'ok': False, 'failure_class': 'NETWORK_ERROR', 'attempts': 1},
    {'ok': False, 'failure_class': 'TIMEOUT', 'attempts': 0},
    {'ok': False, 'failure_class': 'TIMEOUT', 'attempts': True},
    {'ok': False, 'failure_class': 'TIMEOUT', 'attempts': 1, 'status_code': 429},
    {'ok': False}, LIVE,
])
def test_no_retry_for_other_results(monkeypatch, failure):
    fetch = Mock(return_value=failure)
    wait = Mock()
    monkeypatch.setattr(recovery.time, 'sleep', wait)
    assert recovery.fetch_forecast(fetch, 16, 108, 7) is failure
    fetch.assert_called_once_with(16, 108, 7)
    wait.assert_not_called()


def test_no_retry_when_parent_budget_is_short(monkeypatch):
    fetch = Mock(return_value=TIMEOUT)
    wait = Mock()
    monkeypatch.setattr(recovery.time, 'sleep', wait)
    with provider_budget(2):
        assert recovery.fetch_forecast(fetch, 16, 108, 7) is TIMEOUT
        assert remaining() <= 2
    fetch.assert_called_once()
    wait.assert_not_called()


@pytest.mark.parametrize('second,attempts', [(TIMEOUT, 2), ({'ok': False, 'failure_class': 'RATE_LIMIT', 'status_code': 429, 'attempts': 1}, 2), ({'ok': False, 'failure_class': 'WEATHER_QUEUE_TIMEOUT', 'attempts': 0}, 1)])
def test_second_failure_remains_error_no_third_call(monkeypatch, second, attempts):
    fetch = Mock(side_effect=[TIMEOUT, second])
    monkeypatch.setattr(recovery.time, 'sleep', Mock())
    out = recovery.fetch_forecast(fetch, 16, 108, 7)
    assert out['ok'] is False and out['attempts'] == attempts
    assert out['timeout_recovery'] == 'UNAVAILABLE' and out['failure_class'] == second['failure_class']
    assert fetch.call_count == 2 and 'data' not in out


def test_budget_consumed_during_wait_does_not_retry(monkeypatch):
    fetch = Mock(return_value=TIMEOUT)
    check = Mock(side_effect=[True, False])
    monkeypatch.setattr(recovery, 'can_wait', check)
    monkeypatch.setattr(recovery.time, 'sleep', Mock())
    assert recovery.fetch_forecast(fetch, 16, 108, 7) is TIMEOUT
    fetch.assert_called_once()
