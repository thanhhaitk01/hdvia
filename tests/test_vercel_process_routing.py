import unittest
from unittest.mock import MagicMock
from vercel_process_routing import routing_report,read_receipts,classify_tick
from hdvia_evolution_control import PROCESS_IDS

ENABLED_NATIVE_FIXTURE = {
    "VERCEL_ENV": "production",
    "HDVIA_NATIVE_CRON_ENABLED": "1",
    "HDVIA_AUTOMATION_STOP": "0",
    "CRON_SECRET": "x" * 32,
}

class VercelProcessRoutingTests(unittest.TestCase):
    def test_exact_28_not_claimed_running(self):
        r=routing_report({},{"state":"NO_TICK_RECEIPT","latest":None})
        self.assertEqual([x["id"] for x in r["processes"]],list(PROCESS_IDS))
        self.assertEqual(sum(r["routes"].values()),28)
        self.assertFalse(r["all_processes_running"])
        self.assertTrue(all(x["acceptance"]=="NOT_VERIFIED" for x in r["processes"]))
        self.assertEqual(r["routes"]["HOLD_SHARED_LEDGER"],7)
    def test_receipt_does_not_promote_other_lanes(self):
        env=ENABLED_NATIVE_FIXTURE
        r=routing_report(env,{"state":"RECEIPT_PRESENT","latest":{"slot":10,"status":"WEATHER_COMPLETED","weather_count":1,"weather_failed":0}},clock=lambda:3000)
        self.assertTrue(r["native_enabled"])
        rows={x["id"]:x for x in r["processes"]}
        self.assertEqual(rows["09"]["runtime_state"],"PARTIAL_TICK_RECEIPT_REVIEW")
        self.assertEqual(rows["02"]["runtime_state"],"HOLD_SHARED_LEDGER_AND_WORKER")
        self.assertEqual(rows["27"]["runtime_state"],"PLAN_ONLY")
        self.assertFalse(r["all_processes_running"])
    def test_sqlite_is_not_durable_receipt(self):
        c=MagicMock(backend="sqlite")
        self.assertEqual(read_receipts(lambda:c)["state"],"HOLD_PERSISTENT_POSTGRES")
        c.execute.assert_not_called()
        c.close.assert_called_once()
    def test_missing_table_is_hold(self):
        c=MagicMock(backend="postgres")
        c.execute.return_value.fetchone.return_value={"present":False}
        self.assertEqual(read_receipts(lambda:c)["state"],"HOLD_TICK_MIGRATION")
        c.close.assert_called_once()

    def test_connection_failure_stays_a_hold(self):
        def unavailable():
            raise RuntimeError("fixture connection failure")
        self.assertEqual(read_receipts(unavailable),
                         {"state":"HOLD_RECEIPT_UNAVAILABLE","latest":None})

    def test_close_failure_does_not_erase_receipt_state(self):
        c=MagicMock(backend="postgres")
        c.execute.return_value.fetchone.return_value={"present":False}
        c.close.side_effect=RuntimeError("fixture close failure")
        self.assertEqual(read_receipts(lambda:c)["state"],"HOLD_TICK_MIGRATION")

    def test_tick_freshness_and_failure_states(self):
        fresh={"slot":10,"status":"WEATHER_COMPLETED","weather_count":1,"weather_failed":0}
        clock=lambda: 3000
        self.assertEqual(classify_tick(fresh,clock=clock),"RECEIPT_PRESENT")
        for changes, expected in [
            ({"slot":7},"HOLD_STALE_TICK_RECEIPT"),
            ({"slot":11},"HOLD_INVALID_TICK_RECEIPT"),
            ({"status":"STARTED"},"HOLD_TICK_RECONCILIATION"),
            ({"status":"WEATHER_DEGRADED"},"HOLD_TICK_RECONCILIATION"),
            ({"weather_failed":1},"HOLD_INVALID_TICK_RECEIPT"),
            ({"weather_count":4},"HOLD_INVALID_TICK_RECEIPT"),
        ]:
            with self.subTest(changes=changes):
                row={**fresh,**changes}
                state=classify_tick(row,clock=clock)
                self.assertEqual(state,expected)
                env=ENABLED_NATIVE_FIXTURE
                report=routing_report(env,{"state":state,"latest":row})
                self.assertEqual({x["id"]:x for x in report["processes"]}["09"]["runtime_state"],expected)
                self.assertIn("09",report["supervision"]["held_processes"])
                self.assertFalse(report["all_processes_running"])

    def test_receipt_reader_classifies_database_row(self):
        c=MagicMock(backend="postgres")
        c.execute.return_value.fetchone.side_effect=[
            {"present":True},
            {"slot":7,"status":"WEATHER_COMPLETED","weather_count":1,"weather_failed":0},
        ]
        self.assertEqual(read_receipts(lambda:c,clock=lambda:3000)["state"],"HOLD_STALE_TICK_RECEIPT")
        c.close.assert_called_once()

    def test_admin_history_keeps_last_success_without_promoting_latest_tick(self):
        from datetime import datetime, timezone

        finished = datetime.fromtimestamp(2700, timezone.utc)
        c = MagicMock(backend="postgres")
        c.execute.return_value.fetchone.side_effect = [
            {"present": True},
            {"slot": 10, "status": "WEATHER_COMPLETED", "weather_count": 1, "weather_failed": 0},
            {"slot": 9, "finished_at": finished},
        ]
        report = read_receipts(lambda: c, clock=lambda: 3000, include_history=True)
        self.assertEqual(report["state"], "HOLD_INVALID_TICK_RECEIPT")
        self.assertEqual(report["last_success_at"], finished)


    def test_technical_review_has_all_owners_without_acceptance(self):
        from hdvia_evolution_control import technical_runtime_review
        report=routing_report({},{"state":"NO_TICK_RECEIPT","latest":None})
        review=report["technical_followup"]
        self.assertEqual([t["process_id"] for t in review["tasks"]],list(PROCESS_IDS))
        self.assertFalse(review["release_authorized"])
        self.assertFalse(review["independent_monitor_verified"])
        self.assertTrue(all(not t["execution_authorized"] for t in review["tasks"]))
        self.assertEqual(review["tasks"][0]["next_action"],"RECONCILE_RUNTIME_HOLD")
        self.assertEqual(review["tasks"][26]["next_action"],"REVIEW_SUPERVISED_IMPLEMENTATION")
        rows=report["processes"]
        with self.assertRaises(ValueError):
            technical_runtime_review(rows[:-1])
        with self.assertRaises(ValueError):
            technical_runtime_review([*rows[:-1],rows[0]])

    def test_malformed_tick_and_clock_are_held(self):
        self.assertEqual(classify_tick([]),"HOLD_INVALID_TICK_RECEIPT")
        self.assertEqual(classify_tick({},clock=lambda:float("nan")),"HOLD_INVALID_TICK_RECEIPT")


    def test_idle_tick_not_counted_as_executed_weather_work(self):
        env=ENABLED_NATIVE_FIXTURE
        row={"slot":10,"status":"WEATHER_COMPLETED","weather_count":0,"weather_failed":0}
        report=routing_report(env,{"state":classify_tick(row,clock=lambda:3000),"latest":row},clock=lambda:3000)
        self.assertEqual(report["weather_work"],"IDLE_NO_DUE_WEATHER")
        self.assertEqual(report["supervision"]["accepted_process_count"],0)
        self.assertFalse(report["all_processes_running"])


    def test_positive_label_cannot_override_bad_or_stale_receipt(self):
        env=ENABLED_NATIVE_FIXTURE
        fresh={"slot":10,"status":"WEATHER_COMPLETED","weather_count":1,"weather_failed":0}
        for row in (None,{"slot":10},{**fresh,"slot":7},{**fresh,"weather_failed":1}):
            report=routing_report(env,{"state":"RECEIPT_PRESENT","latest":row},clock=lambda:3000)
            self.assertEqual(report["weather_work"],"NOT_OBSERVED")
            self.assertIn("09",report["supervision"]["held_processes"])
            self.assertFalse(report["all_processes_running"])


    def test_unknown_or_process_state_cannot_enter_tick_inventory(self):
        env=ENABLED_NATIVE_FIXTURE
        for state in ("PLAN_ONLY","PARTIAL_TICK_RECEIPT_REVIEW","ACCEPTED",None,[]):
            report=routing_report(env,{"state":state,"latest":None},clock=lambda:3000)
            self.assertEqual(report["tick_receipt"]["state"],"HOLD_INVALID_TICK_RECEIPT")
            self.assertIn("09",report["supervision"]["held_processes"])
            self.assertEqual(report["supervision"]["plan_only_processes"],["27","28"])
            self.assertEqual(report["supervision"]["accepted_process_count"],0)
