import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import public_apis as api


class ForecastCooldownTests(unittest.TestCase):
    def test_one_rejection_suppresses_fifteen_more_network_calls(self):
        error = HTTPError("https://api.open-meteo.com/v1/forecast", 429,
                          "rate limited", {"Retry-After": "120"}, io.BytesIO())
        with patch.object(api, "_WEATHER_COOLDOWN_UNTIL", 0.0), \
                patch("public_apis.time.monotonic", return_value=100.0) as clock, \
                patch("public_apis.urllib.request.urlopen", side_effect=error) as opened, \
                patch("public_apis.time.sleep") as sleep:
            first = api.weather(16.0, 108.0)
            self.assertEqual(first["failure_class"], "RATE_LIMIT")
            self.assertEqual(first["attempts"], 1)
            for i in range(15):
                result = api.weather(16.0 + i / 100, 108.0)
                self.assertEqual(result["failure_class"], "RATE_LIMIT_COOLDOWN")
                self.assertIsNone(result["status_code"])
                self.assertEqual(result["attempts"], 0)
                self.assertFalse(result["ok"])
                self.assertNotIn("data", result)
            self.assertEqual(opened.call_count, 1)
            clock.return_value = 219.0
            self.assertEqual(api.weather(17.0, 108.0)["attempts"], 0)
            clock.return_value = 220.0
            self.assertEqual(api.weather(17.0, 108.0)["attempts"], 1)
            self.assertEqual(opened.call_count, 2)
            sleep.assert_not_called()
            print("FORECAST_429_COOLDOWN_REPLAY 1 actual mocked request; 15 suppressed; no stale forecast")

    def test_other_provider_failures_do_not_open_weather_cooldown(self):
        with patch.object(api, "_WEATHER_COOLDOWN_UNTIL", 0.0), \
                patch.object(api.PublicProvider, "get", return_value={
                    "ok": False, "status_code": 503, "attempts": 1}) as get:
            api.weather(16, 108)
            api.weather(17, 108)
            self.assertEqual(get.call_count, 2)
            self.assertEqual(api._WEATHER_COOLDOWN_UNTIL, 0)

    def test_parallel_requests_observe_first_rate_limit_before_network(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor

        first_entered = threading.Event()
        second_waiting = threading.Event()
        release_first = threading.Event()
        underlying = threading.Lock()
        calls_lock = threading.Lock()
        calls = []

        class ObservedGate:
            def acquire(self, **kwargs):
                if underlying.locked():
                    second_waiting.set()
                return underlying.acquire(**kwargs)

            def release(self):
                underlying.release()

        def limited(*args, **kwargs):
            with calls_lock:
                calls.append(1)
            first_entered.set()
            if not release_first.wait(3):
                raise AssertionError("test did not release first request")
            return {"ok": False, "status_code": 429,
                    "failure_class": "RATE_LIMIT", "attempts": 1,
                    "retry_after_seconds": 120}

        with patch.object(api, "_WEATHER_COOLDOWN_UNTIL", 0.0), \
                patch.object(api, "_WEATHER_REQUEST_LOCK", ObservedGate()), \
                patch.object(api.PublicProvider, "get", side_effect=limited):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(api.weather, 16.0, 108.0)
                try:
                    self.assertTrue(first_entered.wait(2))
                    second = pool.submit(api.weather, 17.0, 108.0)
                    self.assertTrue(second_waiting.wait(2))
                finally:
                    release_first.set()
                self.assertEqual(first.result(timeout=3)["failure_class"], "RATE_LIMIT")
                result = second.result(timeout=3)
                self.assertEqual(result["failure_class"], "RATE_LIMIT_COOLDOWN")
                self.assertEqual(result["attempts"], 0)
                self.assertEqual(calls, [1])

    def test_queue_budget_timeout_never_calls_provider(self):
        from provider_budget import provider_budget
        with patch.object(api.PublicProvider, "get") as get, provider_budget(1), patch("provider_budget.time.monotonic", return_value=float("inf")):
            result = api.weather(16.0, 108.0)
        get.assert_not_called()
        self.assertEqual(result["failure_class"], "WEATHER_QUEUE_TIMEOUT")
        self.assertEqual(result["attempts"], 0)
        self.assertFalse(result["ok"])
        self.assertNotIn("data", result)


if __name__ == "__main__":
    unittest.main()
