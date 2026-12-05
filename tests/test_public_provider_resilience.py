import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from public_apis import PublicProvider, _throttle_public_host


class PublicProviderResilienceTest(unittest.TestCase):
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

    def test_non_public_or_unknown_hosts_are_not_delayed(self):
        with patch("public_apis.time.sleep") as sleep:
            _throttle_public_host("https://api.example.test/data")
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
