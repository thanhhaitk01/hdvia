"""Self-update scheduler contract: isolated execution, no remote mutation."""
import io
import json
import os
from pathlib import Path
import runpy
import sys
from urllib.error import HTTPError
from unittest import TestCase
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


class SelfUpdateSchedulerContract(TestCase):
    def test_self_update_job_endpoint_and_queue_exist(self):
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        for marker in ("knowledge_update_jobs", "/api/v1/self-update/run",
                       "HDVIA_SELF_UPDATE_CRON_TOKEN", "self_update_engine.enrich",
                       "verify_self_update_oidc"):
            self.assertIn(marker, src)

    def test_scheduled_runner_uses_main_only_oidc(self):
        text = (ROOT / ".github/workflows/hdvia-self-update.yml").read_text(encoding="utf-8")
        for marker in ("schedule:", "workflow_dispatch:", "id-token: write",
                       "github.ref == 'refs/heads/main'",
                       "HDVIA_SELF_UPDATE_URL: https://hdvia.vn",
                       "workflow_remote_refresh.py self-update /api/v1/self-update/run 1"):
            self.assertIn(marker, text)
        self.assertNotIn("HDVIA_SELF_UPDATE_CRON_TOKEN", text)

    def run_scheduler(self, *, base="https://hdvia.vn", endpoint="/api/v1/self-update/run",
                      identity=True, payload=None, identity_error=None, remote_error=None):
        oidc_response = MagicMock()
        oidc_response.__enter__.return_value.read.return_value = b'{"value":"fixture-oidc"}'
        remote_response = MagicMock()
        remote_response.__enter__.return_value.status = 200
        remote_response.__enter__.return_value.read.return_value = json.dumps(
            payload if payload is not None else {
                "ok": True, "count": 1,
                "processed": [{"status":"CANDIDATE","candidate_stored":True}]
            }).encode()
        env = {"HDVIA_SELF_UPDATE_URL":base,
               "HDVIA_SELF_UPDATE_CRON_TOKEN":"fixture-long-lived-token"}
        if identity:
            env.update(ACTIONS_ID_TOKEN_REQUEST_URL="https://identity.example.invalid/token",
                       ACTIONS_ID_TOKEN_REQUEST_TOKEN="fixture-request-credential")
        with patch.dict(os.environ, env, clear=True), \
             patch.object(sys, "argv", ["workflow_remote_refresh.py", "self-update", endpoint, "5"]), \
             patch("urllib.request.urlopen", return_value=oidc_response, side_effect=identity_error) as get_identity, \
             patch("urllib.request.build_opener") as opener, \
             patch("workflow_resilience.save_state") as save, \
             patch("workflow_resilience.call_json") as legacy, \
             patch("sys.stdout", new_callable=io.StringIO):
            opener.return_value.open.return_value = remote_response
            opener.return_value.open.side_effect = remote_error
            with self.assertRaises(SystemExit) as result:
                runpy.run_path(str(ROOT / "workflow_remote_refresh.py"), run_name="__main__")
            legacy.assert_not_called()
            save.assert_called_once()
            return result.exception.code, get_identity, opener, save

    def test_authenticated_candidate_only_response(self):
        code, identity, opener, save = self.run_scheduler()
        self.assertEqual(code, 0)
        identity.assert_called_once()
        self.assertIn("audience=hdvia-self-update", identity.call_args.args[0].full_url)
        opener.assert_called_once()
        redirect = opener.call_args.args[0]
        self.assertIsNone(redirect.redirect_request(None, None, 302, "", {}, "https://example.invalid"))
        opener.return_value.open.assert_called_once()
        req = opener.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url, "https://hdvia.vn/api/v1/self-update/run")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Authorization"), "Bearer fixture-oidc")
        self.assertEqual(json.loads(req.data), {"limit": 5})
        self.assertEqual(save.call_args.args, ("self-update", "SUCCESS"))

    def test_missing_identity_never_falls_back_to_operator_token(self):
        code, identity, opener, save = self.run_scheduler(identity=False)
        self.assertEqual(code, 1)
        identity.assert_not_called()
        opener.assert_not_called()
        self.assertEqual(save.call_args.args, ("self-update", "DEGRADED"))

        self.assertEqual(save.call_args.kwargs["remote"]["recovery_action"], "HOLD_AUTH_REVIEW")
        error = HTTPError("https://identity.example.invalid", 403, "PRIVATE_DETAIL", {}, None)
        code, identity, opener, save = self.run_scheduler(identity_error=error)
        self.assertEqual(code, 1)
        identity.assert_called_once()
        opener.assert_not_called()
        report = save.call_args.kwargs["remote"]
        self.assertEqual(report["phase"], "OIDC_TOKEN")
        self.assertEqual(report["http_status"], 403)
        self.assertEqual(report["recovery_action"], "HOLD_AUTH_REVIEW")
        self.assertNotIn("PRIVATE_DETAIL", json.dumps(report))

    def test_wrong_destination_never_requests_identity_or_remote(self):
        for kwargs in ({"base":"https://www.hdvia.vn"}, {"base":"https://example.invalid"}, {"endpoint":"/other"}):
            with self.subTest(kwargs=kwargs):
                code, identity, opener, save = self.run_scheduler(**kwargs)
                self.assertEqual(code, 1)
                identity.assert_not_called()
                opener.assert_not_called()
                self.assertEqual(save.call_args.kwargs["remote"]["reason"], "INVALID_SELF_UPDATE_TARGET")

    def test_unverified_response_is_not_success(self):
        for payload in (
            {"ok":True,"count":1,"processed":[{"status":"FAILED","candidate_stored":False}]},
            {"ok":True,"count":1,"processed":[{"status":"VERIFIED","candidate_stored":True}]},
            {"ok":True,"count":True,"processed":[]},
            {"ok":True,"count":6,"processed":[]},
            {"ok":True,"count":1,"processed":[]},
            ["invalid response shape"],
        ):
            with self.subTest(payload=payload):
                code, identity, opener, save = self.run_scheduler(payload=payload)
                self.assertEqual(code, 1)
                self.assertEqual(save.call_args.args, ("self-update", "DEGRADED"))
                self.assertEqual(save.call_args.kwargs["remote"]["reason"], "SELF_UPDATE_RESULT_NOT_VERIFIED")
                opener.return_value.open.assert_called_once()


        # A failed remote POST is not safe to repeat automatically.
        for status, action in ((401,"HOLD_AUTH_REVIEW"), (302,"HOLD_REDIRECT_REVIEW"),
                               (429,"REVIEW_REMOTE_RESULT_BEFORE_RETRY"),
                               (503,"REVIEW_REMOTE_RESULT_BEFORE_RETRY")):
            with self.subTest(http_status=status):
                error=HTTPError("https://example.invalid",status,"PRIVATE_DETAIL",{},None)
                code, identity, opener, save=self.run_scheduler(remote_error=error)
                self.assertEqual(code,1)
                identity.assert_called_once()
                opener.return_value.open.assert_called_once()
                report=save.call_args.kwargs["remote"]
                self.assertEqual(report["phase"],"SELF_UPDATE_REQUEST")
                self.assertEqual(report["http_status"],status)
                self.assertEqual(report["recovery_action"],action)
                self.assertNotIn("PRIVATE_DETAIL",json.dumps(report))
                self.assertNotIn("example.invalid",json.dumps(report))

    def test_weather_503_reports_safe_diagnostics_without_retry(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"value":"fixture-oidc"}'
        error = HTTPError("https://hdvia.vn", 503, "PRIVATE_DETAIL",
                          {"Retry-After": "PRIVATE_HEADER"}, None)
        env = {"HDVIA_SELF_UPDATE_URL": "https://hdvia.vn",
               "ACTIONS_ID_TOKEN_REQUEST_URL": "https://identity.example.invalid/token",
               "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "fixture-request-credential"}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(sys, "argv", ["workflow_remote_refresh.py", "weather-watch",
                                        "/api/v1/weather-watch/refresh", "25"]), \
             patch("urllib.request.urlopen", return_value=response), \
             patch("urllib.request.build_opener") as opener, \
             patch("workflow_resilience.save_state") as save, \
             patch("sys.stdout", new_callable=io.StringIO):
            opener.return_value.open.side_effect = error
            with self.assertRaises(SystemExit) as result:
                runpy.run_path(str(ROOT / "workflow_remote_refresh.py"), run_name="__main__")
        self.assertEqual(result.exception.code, 1)
        opener.return_value.open.assert_called_once()
        save.assert_called_once()
        report = save.call_args.kwargs["remote"]
        self.assertEqual(report["phase"], "WEATHER_REFRESH_REQUEST")
        self.assertEqual(report["http_status"], 503)
        self.assertIs(report["retry_after_present"], True)
        self.assertEqual(report["recovery_action"], "REVIEW_REMOTE_RESULT_BEFORE_RETRY")
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertNotIn("fixture-oidc", json.dumps(report))


    def test_weather_success_keeps_only_count(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"value":"fixture-oidc"}'
        env = {"HDVIA_SELF_UPDATE_URL": "https://hdvia.vn",
               "ACTIONS_ID_TOKEN_REQUEST_URL": "https://identity.example.invalid/token",
               "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "fixture-request-credential"}
        for count, expected in [(1, 0), (4, 1)]:
            with patch.dict(os.environ, env, clear=True), \
                 patch.object(sys, "argv", ["workflow_remote_refresh.py", "weather-watch",
                                            "/api/v1/weather-watch/refresh", "3"]), \
                 patch("urllib.request.urlopen", return_value=response), \
                 patch("urllib.request.build_opener") as opener, \
                 patch("workflow_resilience.save_state") as save, \
                 patch("sys.stdout", new_callable=io.StringIO) as stdout:
                remote = opener.return_value.open.return_value.__enter__.return_value
                remote.status = 200
                remote.read.return_value = json.dumps({"ok": True, "count": count, "failed": 0,
                    "updated": [{"name": "PRIVATE_PLACE", "days": 7}] * count}).encode()
                with self.assertRaises(SystemExit) as exit_result:
                    runpy.run_path(str(ROOT / "workflow_remote_refresh.py"), run_name="__main__")
                self.assertEqual(exit_result.exception.code, expected)
                report = save.call_args.kwargs["remote"]
                self.assertNotIn("PRIVATE_PLACE", stdout.getvalue() + json.dumps(report))
                self.assertNotIn("response", report)
                if expected == 0:
                    self.assertEqual(report["count"], count)
