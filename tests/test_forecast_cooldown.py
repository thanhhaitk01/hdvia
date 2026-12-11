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

if __name__ == "__main__":
    unittest.main()
