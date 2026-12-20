"""Bounded recovery for read-only forecast requests in the adapter layer."""
import time
from provider_budget import provider_budget, can_wait


def fetch_forecast(fetch, lat, lon, days):
    """Keep the provider's single-attempt and HTTP 429 cooldown contracts.

    One extra same-scope read is allowed only on a transport timeout, within
    a cooperative nine-second window and the caller's existing deadline.
    No stale forecast, alternate provider, or synthetic success is returned.
    """
    started = time.perf_counter()
    with provider_budget(9.0):
        first = fetch(lat, lon, days)
        if not (isinstance(first, dict) and first.get('ok') is False
                and first.get('failure_class') == 'TIMEOUT'
                and first.get('status_code') is None
                and type(first.get('attempts')) is int and first['attempts'] == 1
                and can_wait(2.75)):
            return first
        time.sleep(0.25)
        if not can_wait(2.5):
            return first
        with provider_budget(2.5):
            second = fetch(lat, lon, days)
        if not isinstance(second, dict):
            return first
        out = dict(second)
        attempts = out.get('attempts')
        out['attempts'] = 1 + attempts if type(attempts) is int and attempts in (0, 1) else 1
        out['timeout_recovery'] = 'RECOVERED' if out.get('ok') is True else 'UNAVAILABLE'
        out['initial_failure_class'] = 'TIMEOUT'
        out['latency_ms'] = round((time.perf_counter() - started) * 1000, 1)
        return out
