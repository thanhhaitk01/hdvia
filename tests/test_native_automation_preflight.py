"""No scheduler, secrets, database or external service needed."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from vercel_process_routing import routing_report


class NativePreflightTests(unittest.TestCase):
    def setUp(self):
        self.env = {"VERCEL_ENV": "production", "HDVIA_NATIVE_CRON_ENABLED": "1",
                    "HDVIA_AUTOMATION_STOP": "0", "CRON_SECRET": "x" * 32}
        self.missing = {"state": "NO_TICK_RECEIPT", "latest": None}
        self.completed = {"state": "RECEIPT_PRESENT", "latest": {
            "slot": 10, "status": "WEATHER_COMPLETED", "weather_count": 1, "weather_failed": 0}}

    def inspect(self, *, env=None, receipt=None):
        report = routing_report(self.env if env is None else env,
                                self.missing if receipt is None else receipt, clock=lambda: 3000)
        status = report["native_preflight"]
        self.assertFalse(status["execution_authorized"])
        self.assertFalse(status["release_authorized"])
        self.assertFalse(status["independent_monitor_verified"])
        self.assertFalse(report["all_processes_running"])
        self.assertEqual(report["supervision"]["accepted_process_count"], 0)
        self.assertEqual(len(report["processes"]), 28)
        self.assertNotIn(self.env["CRON_SECRET"], json.dumps(report))
        return status

    def test_packaged_website_cannot_activate_native_writer(self):
        status = self.inspect()
        self.assertEqual(status["schedule_state"], "NO_SCHEDULE_IN_MANIFEST")
        self.assertEqual(status["writer_state"], "HOLD_COORDINATOR_WRITER_REQUIRED")
        self.assertEqual(status["receipt_state"], "NO_TICK_RECEIPT")
        self.assertTrue(status["legacy_delegated"])
        self.assertTrue(status["handoff_gap"])
        self.assertEqual(status["state"], "HOLD_LEGACY_DELEGATION_GAP")
        self.assertIn("NO_SCHEDULE_IN_MANIFEST", status["holds"])
        self.assertIn("HOLD_COORDINATOR_WRITER_REQUIRED", status["holds"])

    def test_admin_status_forwards_preflight_without_another_database_read(self):
        from admin_operations import automation_status

        def no_database():
            self.fail("preflight made an extra database call")

        receipt = {**self.missing, "last_success_slot": 10}
        with patch("admin_operations.read_receipts", return_value=receipt) as read:
            status = automation_status(no_database, self.env)
        read.assert_called_once_with(no_database, include_history=True)
        self.assertEqual(status["native_preflight"], self.inspect())
        self.assertEqual(status["last_success_window"], "1970-01-01T00:50:00Z")
        self.assertEqual(len(status["processes"]), 28)
        self.assertNotIn(self.env["CRON_SECRET"], json.dumps(status))

    def test_dashboard_explains_schedule_and_writer_holds_and_conditional_alarm(self):
        from admin_operations import automation_status
        from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

        template = Environment(autoescape=True, loader=ChoiceLoader([
            DictLoader({"base.html": "{% block content %}{% endblock %}"}),
            FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"),
        ])).get_template("admin_dashboard.html")
        alarm = "Lịch cũ đã nhường quyền"
        for env, delegated in ((self.env, True), ({}, False)):
            with patch("admin_operations.read_receipts", return_value=self.missing.copy()):
                data = automation_status(None, env)
            html = template.render(automation=data, stats={}, processes=[], learning={},
                                   backend="postgres", user={"role": "ADMIN"})
            self.assertEqual(alarm in html, delegated)
            self.assertIn("Bản này chưa khai báo lịch", html)
            self.assertIn("Cần bộ điều phối riêng để ghi biên nhận", html)
            self.assertNotIn(self.env["CRON_SECRET"], html)
            self.assertNotIn("HOLD_COORDINATOR_WRITER_REQUIRED", html)

    def test_ownership_differs_from_environment_gate_and_receipt(self):
        for overrides in ({"CRON_SECRET": ""}, {"HDVIA_AUTOMATION_STOP": "1"},
                          {"HDVIA_AUTOMATION_STOP": ""}):
            with self.subTest(keys=list(overrides)):
                status = self.inspect(env={**self.env, **overrides}, receipt=self.completed)
                self.assertTrue(status["legacy_delegated"])
                self.assertTrue(status["handoff_gap"])
                self.assertIn("HOLD_NATIVE_DISABLED", status["holds"])
        for overrides in ({"VERCEL_ENV": "preview"}, {"HDVIA_NATIVE_CRON_ENABLED": "0"}):
            status = self.inspect(env={**self.env, **overrides})
            self.assertFalse(status["legacy_delegated"])
            self.assertFalse(status["handoff_gap"])
            self.assertIn("HOLD_NATIVE_DISABLED", status["holds"])

    def test_invalid_stale_or_unfinished_receipts_never_clear_handoff_alarm(self):
        for changes, expected in (({"slot": 7}, "HOLD_STALE_TICK_RECEIPT"),
                                  ({"weather_failed": 1}, "HOLD_INVALID_TICK_RECEIPT"),
                                  ({"status": "STARTED"}, "HOLD_TICK_RECONCILIATION")):
            with self.subTest(changes=changes):
                status = self.inspect(receipt={"state": "RECEIPT_PRESENT",
                                               "latest": {**self.completed["latest"], **changes}})
                self.assertTrue(status["handoff_gap"])
                self.assertEqual(status["receipt_state"], expected)
        status = self.inspect(receipt={"state": "NO_TICK_RECEIPT", "latest": {"slot": 10}})
        self.assertTrue(status["handoff_gap"])
        self.assertEqual(status["receipt_state"], "HOLD_INVALID_TICK_RECEIPT")

    def test_fresh_receipt_cannot_grant_permissions_or_prove_schedule(self):
        for count in (0, 1):
            receipt = {**self.completed, "latest": {**self.completed["latest"], "weather_count": count}}
            status = self.inspect(receipt=receipt)
            self.assertFalse(status["handoff_gap"])
            self.assertEqual(status["state"], "HOLD_COORDINATOR_WRITER_REQUIRED")
            self.assertIn("NO_SCHEDULE_IN_MANIFEST", status["holds"])

    def test_missing_malformed_or_unexpected_files_fail_closed_without_echo(self):
        with TemporaryDirectory() as tmp, patch("native_automation_preflight.ROOT", Path(tmp)):
            root = Path(tmp)
            acl = root/"migrations"/"007_web_runtime_acl.json"
            acl.parent.mkdir()
            job = {"path": "/api/internal/automation/tick", "schedule": "*/5 * * * *"}
            status = self.inspect()
            self.assertEqual(status["writer_state"], "HOLD_WEB_RUNTIME_ACL_UNAVAILABLE")
            self.assertEqual(status["schedule_state"], "HOLD_SCHEDULE_MANIFEST_UNAVAILABLE")
            for data in ("[", "null", '{"crons":[0]}', '{"crons":"private-marker"}', '{"crons":null}'):
                (root/"vercel.json").write_text(data)
                acl.write_text(data)
                status = self.inspect()
                self.assertTrue(status["schedule_state"].startswith("HOLD_"))
                self.assertTrue(status["writer_state"].startswith("HOLD_"))
                self.assertNotIn("private-marker", json.dumps(status))
            acl.write_text(json.dumps({"role": "hdvia_runtime", "tables": {
                "hdvia_native_automation_tick": ["INSERT", "UPDATE"]}}))
            for jobs, expected in (([job], "SCHEDULE_DECLARED_ONLY"),
                                   ([job, job], "HOLD_SCHEDULE_MISMATCH"),
                                   ([dict(job, schedule="0 * * * *")], "HOLD_SCHEDULE_MISMATCH"),
                                   ([dict(job, path="/other")], "NO_SCHEDULE_IN_MANIFEST")):
                (root/"vercel.json").write_text(json.dumps({"crons": jobs}))
                status = self.inspect(receipt=self.completed)
                self.assertEqual(status["schedule_state"], expected)
                self.assertEqual(status["state"], "HOLD_WEB_RUNTIME_ACL_DRIFT")
