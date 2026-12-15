import unittest
from unittest.mock import MagicMock
from vercel_automation_tick import authorized,native_enabled,native_owns,run_tick

class NativeTickTests(unittest.TestCase):
    def test_exact_secret_and_production_gate(self):
        env={"VERCEL_ENV":"production","CRON_SECRET":"x"*32,"HDVIA_NATIVE_CRON_ENABLED":"1"}
        self.assertTrue(authorized(env,"Bearer "+"x"*32))
        self.assertTrue(native_enabled(env))
        for patch in ({"CRON_SECRET":""},{"VERCEL_ENV":"preview"}):
            self.assertFalse(authorized({**env,**patch},"Bearer "+"x"*32))
        self.assertFalse(authorized(env,"Bearer wrong"))
        self.assertFalse(native_enabled({**env,"HDVIA_AUTOMATION_STOP":"1"}))
        self.assertTrue(native_owns({**env,"HDVIA_AUTOMATION_STOP":"1"}))
        self.assertTrue(native_owns({**env,"CRON_SECRET":""}))
        self.assertFalse(native_enabled({**env,"HDVIA_NATIVE_CRON_ENABLED":"0"}))

    def test_duplicate_never_calls_provider(self):
        conn=MagicMock(backend="postgres")
        conn.execute.return_value.rowcount=0
        conn.execute.return_value.fetchone.return_value={"status":"WEATHER_COMPLETED"}
        refresh=MagicMock()
        result=run_tick(lambda:conn,refresh,clock=lambda:600)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"],"ALREADY_CLAIMED")
        refresh.assert_not_called()
        conn.commit.assert_called_once()

    def test_duplicate_incomplete_or_failed_never_reports_success(self):
        for receipt in ({"status":"STARTED"}, {"status":"WEATHER_DEGRADED"},
                        {"status":"HOLD_RECONCILE"}, {"status":"UNKNOWN"}, None):
            with self.subTest(receipt=receipt):
                conn=MagicMock(backend="postgres")
                conn.execute.return_value.rowcount=0
                conn.execute.return_value.fetchone.return_value=receipt
                refresh=MagicMock()
                result=run_tick(lambda:conn,refresh,clock=lambda:600)
                self.assertFalse(result["ok"])
                self.assertEqual(result["status"],"HOLD_RECONCILE")
                self.assertEqual(result["executed"],0)
                refresh.assert_not_called()

    def test_commit_before_bounded_refresh(self):
        conn=MagicMock(backend="postgres")
        conn.execute.return_value.rowcount=1
        def refresh(limit):
            self.assertEqual(limit,3)
            conn.commit.assert_called_once()
            return {"ok":True,"count":1,"failed":0}
        result=run_tick(lambda:conn,refresh,clock=lambda:600)
        self.assertEqual(result["status"],"WEATHER_COMPLETED")
        self.assertEqual(result["weather_count"],1)
        self.assertEqual(result["published"],0)
        self.assertEqual(conn.commit.call_count,2)

    def test_failure_is_not_success(self):
        conn=MagicMock(backend="postgres")
        conn.execute.return_value.rowcount=1
        result=run_tick(lambda:conn,MagicMock(side_effect=TimeoutError),clock=lambda:600)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"],"HOLD_RECONCILE")

    def test_no_sqlite_fallback(self):
        conn=MagicMock(backend="sqlite")
        refresh=MagicMock()
        with self.assertRaises(RuntimeError):
            run_tick(lambda:conn,refresh,clock=lambda:600)
        refresh.assert_not_called()
        conn.execute.assert_not_called()
