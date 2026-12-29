import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from public_apis import PublicProvider, _throttle_public_host


class PublicProviderResilienceTest(unittest.TestCase):
    def setUp(self):
        # A provider cooldown persists for a worker, not between unrelated fixtures.
        cooldown = patch("public_apis._HOST_COOLDOWN_UNTIL", {})
        cooldown.start()
        self.addCleanup(cooldown.stop)

    def test_retries_transient_rate_limit_then_succeeds(self):
        provider = PublicProvider("test", "https://api.example.test", "test")
        response = type("Response", (), {
            "status": 200,
            "headers": type("Headers", (), {"get_content_charset": lambda self: "utf-8"})(),
            "read": lambda self, n: b'{"ok":true}',
            "__enter__": lambda self: self,
            "__exit__": lambda self, *args: False,
        })()
        error = HTTPError("https://api.example.test/x", 429, "rate limited", {"Retry-After": "0"}, io.BytesIO(b""))
        with patch("public_apis._throttle_public_host"), \
             patch("public_apis.urllib.request.urlopen", side_effect=[error, response]) as opened, \
             patch("public_apis.time.sleep") as sleep:
            result = provider.get("/x")
        self.assertTrue(result["ok"])
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(opened.call_count, 2)
        sleep.assert_called_once_with(0.0)

    def test_does_not_retry_permanent_not_found(self):
        provider = PublicProvider("test", "https://api.example.test", "test")
        error = HTTPError("https://api.example.test/x", 404, "not found", {}, io.BytesIO(b""))
        with patch("public_apis._throttle_public_host"), \
             patch("public_apis.urllib.request.urlopen", side_effect=error) as opened, \
             patch("public_apis.time.sleep") as sleep:
            result = provider.get("/x")
        self.assertFalse(result["ok"])
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(opened.call_count, 1)
        sleep.assert_not_called()

    def test_failure_diagnostics_distinguish_http_rate_limit_and_timeout(self):
        from urllib.error import URLError
        provider = PublicProvider("test", "https://api.example.test", "test")
        fixtures = [
            (HTTPError("https://api.example.test/x", 429, "limit", {}, io.BytesIO()), 429, "RATE_LIMIT"),
            (HTTPError("https://api.example.test/x", 503, "outage", {}, io.BytesIO()), 503, "HTTP_ERROR"),
            (URLError(TimeoutError("fixture timeout")), None, "TIMEOUT"),
            (URLError("fixture dns"), None, "NETWORK_ERROR"),
        ]
        for error, code, label in fixtures:
            with self.subTest(label=label), patch("public_apis.urllib.request.urlopen", side_effect=error) as opened:
                result = provider.get("/x", max_attempts=1)
                self.assertFalse(result["ok"])
                self.assertEqual(result["status_code"], code)
                self.assertEqual(result["failure_class"], label)
                opened.assert_called_once()

    def test_provider_errors_keep_status_without_the_url_body_or_credentials(self):
        from urllib.error import URLError
        from public_apis import overpass_query

        sensitive = "fixture-sensitive"
        for call in (lambda: PublicProvider("test", "https://api.example.test", "test").get(
                         "/x", {"apikey": sensitive}, max_attempts=1), lambda: overpass_query("fixture")):
            error = HTTPError(f"https://api.example.test/?apikey={sensitive}", 429, sensitive,
                              {"Retry-After": "19"}, io.BytesIO(sensitive.encode()))
            with patch("public_apis.urllib.request.urlopen", side_effect=error), patch("public_apis._throttle_public_host"):
                result = call()
            self.assertFalse(result["ok"])
            self.assertEqual(result["status_code"], 429)
            self.assertEqual(result["failure_class"], "RATE_LIMIT")
            self.assertEqual(result["retry_after_seconds"], 19)
            self.assertNotIn(sensitive, str(result))
            self.assertTrue(error.fp.closed)

        with patch("public_apis._HOST_COOLDOWN_UNTIL", {}), \
             patch("public_apis.urllib.request.urlopen", side_effect=URLError(sensitive)):
            result = PublicProvider("test", "https://api.example.test", "test").get(max_attempts=1)
        self.assertEqual(result["failure_class"], "NETWORK_ERROR")
        self.assertNotIn(sensitive, str(result))

    def test_credential_does_not_enable_unaudited_production_quota_or_cache(self):
        import os
        from api_adapters import OpenAPIAdapter
        from public_apis import opentripmap_details

        with patch.dict(os.environ, {"VERCEL_ENV": "production", "HDVIA_LIVE_OPENTRIPMAP": "1",
                                    "OPENTRIPMAP_API_KEY": "fixture"}), \
             patch("public_apis.urllib.request.build_opener") as transport:
            adapter = OpenAPIAdapter()
            result = opentripmap_details("fixture")
            self.assertEqual(result["failure_class"], "SHARED_PROVIDER_LIMIT_REQUIRED")
            self.assertFalse(adapter.status()["providers"]["opentripmap"]["enabled"])
            with patch.object(adapter, "_cached") as cache:
                for row in (adapter.opentripmap_details("fixture"), adapter.opentripmap_places(16, 108)):
                    self.assertTrue(row["disabled"])
                    self.assertEqual(row["attempts"], 0)
                cache.assert_not_called()
            transport.assert_not_called()

    def test_non_public_or_unknown_hosts_are_not_delayed(self):
        with patch("public_apis.time.sleep") as sleep:
            _throttle_public_host("https://api.example.test/data")
        sleep.assert_not_called()


class ProviderBudgetRegressionTest(unittest.TestCase):
    def setUp(self):
        # A provider cooldown persists for a worker, not between unrelated fixtures.
        cooldown = patch("public_apis._HOST_COOLDOWN_UNTIL", {})
        cooldown.start()
        self.addCleanup(cooldown.stop)

    def test_exhausted_scope_does_not_call_network(self):
        from provider_budget import provider_budget
        provider = PublicProvider("test", "https://api.example.test", "test")
        with provider_budget(1), patch("provider_budget.time.monotonic", return_value=float("inf")), patch("public_apis.urllib.request.urlopen") as opened:
            result = provider.get("/x")
        self.assertFalse(result["ok"])
        opened.assert_not_called()

    def test_weather_single_attempt_respects_interactive_deadline(self):
        from provider_budget import provider_budget
        from public_apis import weather
        with patch("public_apis._WEATHER_COOLDOWN_UNTIL", 0.0), \
             patch("public_apis.urllib.request.urlopen", side_effect=TimeoutError("fixture")) as opened, \
             patch("public_apis.time.sleep") as sleep:
            result = weather(16.05, 108.2, 7)
            self.assertFalse(result["ok"])
            self.assertEqual(result["failure_class"], "TIMEOUT")
            opened.assert_called_once()
            self.assertEqual(opened.call_args.kwargs["timeout"], 6)
            opened.reset_mock()
            with provider_budget(2):
                result = weather(16.05, 108.2, 7)
            self.assertFalse(result["ok"])
            opened.assert_called_once()
            self.assertGreater(opened.call_args.kwargs["timeout"], 0)
            self.assertLessEqual(opened.call_args.kwargs["timeout"], 2)
            sleep.assert_not_called()

    def test_retry_delay_cannot_exceed_remaining_budget(self):
        from provider_budget import provider_budget
        provider = PublicProvider("test", "https://api.example.test", "test")
        error = HTTPError("https://api.example.test/x", 429, "rate limited", {"Retry-After": "8"}, io.BytesIO(b""))
        with provider_budget(2), patch("public_apis.urllib.request.urlopen", side_effect=error) as opened, patch("public_apis.time.sleep") as sleep:
            result = provider.get("/x")
        self.assertFalse(result["ok"])
        self.assertEqual(opened.call_count, 1)
        self.assertLessEqual(opened.call_args.kwargs["timeout"], 2)
        sleep.assert_not_called()

    def test_direct_overpass_call_respects_exhausted_budget(self):
        from provider_budget import provider_budget
        from public_apis import overpass_query
        with provider_budget(1), patch("provider_budget.time.monotonic", return_value=float("inf")), patch("public_apis.urllib.request.urlopen") as opened:
            result = overpass_query("[out:json];out;")
        self.assertFalse(result["ok"])
        opened.assert_not_called()

    def test_direct_overpass_call_uses_remaining_budget(self):
        from provider_budget import provider_budget
        from public_apis import overpass_query
        response = type("Response", (), {
            "status": 200, "read": lambda self, n: b'{"elements":[]}',
            "__enter__": lambda self: self,
            "__exit__": lambda self, *args: False,
        })()
        with provider_budget(2), patch("public_apis._throttle_public_host"), patch("public_apis.urllib.request.urlopen", return_value=response) as opened:
            result = overpass_query("[out:json];out;")
        self.assertTrue(result["ok"])
        self.assertLessEqual(opened.call_args.kwargs["timeout"], 2)

    def test_scope_reset_and_thread_deadline(self):
        from provider_budget import provider_budget, remaining, submit_with_budget
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as pool:
            with provider_budget(20):
                self.assertGreater(submit_with_budget(pool, remaining).result(), 0)
                self.assertLessEqual(submit_with_budget(pool, remaining).result(), 20)
            self.assertIsNone(pool.submit(remaining).result())
        self.assertIsNone(remaining())


if __name__ == "__main__":
    unittest.main()
