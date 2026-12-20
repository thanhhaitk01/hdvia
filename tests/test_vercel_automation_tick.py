import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock
from vercel_automation_tick import authorized,native_enabled,native_owns,run_tick

def guarded_db(conn):
    guard=MagicMock(backend="postgres")
    guard.execute.return_value.fetchone.return_value={"acquired":True}
    first=True
    def db():
        nonlocal first
        if first:
            first=False
            return guard
        return conn
    return db

class NativeTickTests(unittest.TestCase):
    def test_exact_secret_and_production_gate(self):
        env={"VERCEL_ENV":"production","CRON_SECRET":"x"*32,"HDVIA_NATIVE_CRON_ENABLED":"1"}
        self.assertTrue(authorized(env,"Bearer "+"x"*32))
        self.assertFalse(native_enabled(env))
        self.assertTrue(native_enabled({**env,"HDVIA_AUTOMATION_STOP":"0"}))
        for patch in ({"CRON_SECRET":""},{"VERCEL_ENV":"preview"}):
            self.assertFalse(authorized({**env,**patch},"Bearer "+"x"*32))
        self.assertFalse(authorized(env,"Bearer wrong"))
        self.assertFalse(native_enabled({**env,"HDVIA_AUTOMATION_STOP":"1"}))
        self.assertTrue(native_owns({**env,"HDVIA_AUTOMATION_STOP":"1"}))
        self.assertTrue(native_owns({**env,"CRON_SECRET":""}))
        self.assertFalse(native_enabled({**env,"HDVIA_NATIVE_CRON_ENABLED":"0","HDVIA_AUTOMATION_STOP":"0"}))

    def test_clean_manifest_and_direct_scheduler_fail_closed(self):
        import app as hd
        from unittest.mock import patch
        manifest = json.loads((Path(__file__).resolve().parents[1] / "vercel.json").read_text())
        self.assertFalse(manifest.get("crons"))
        config = {
            "VERCEL_ENV": "production",
            "HDVIA_NATIVE_CRON_ENABLED": "1",
            "CRON_SECRET": "fixture_only_weather_tick_secret",
        }
        for stop in ({}, {"HDVIA_AUTOMATION_STOP": "1"}):
            with self.subTest(stop=stop), patch.dict(hd.os.environ, {**config, **stop}, clear=True), \
                    patch.object(hd, "database_url") as database_url, \
                    patch.object(hd, "init_db") as bootstrap, \
                    patch.object(hd, "_refresh_weather_watch") as refresh:
                response = hd.app.test_client().get(
                        "/api/internal/automation/tick",
                        headers={"Authorization": "Bearer " + config["CRON_SECRET"]},
                )
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.get_json()["status"], "HOLD_DISABLED")
                database_url.assert_not_called()
                bootstrap.assert_not_called()
                refresh.assert_not_called()

    def test_legacy_scheduler_requires_explicit_unpaused_state(self):
        import app as hd
        from unittest.mock import patch

        with patch.dict(hd.os.environ, {"HDVIA_WEATHER_WATCH_TOKEN": "qa-only"}, clear=True), \
                patch.object(hd, "db") as db, patch.object(hd, "_refresh_weather_watch") as refresh, \
                patch.object(hd, "init_db") as bootstrap:
            response = hd.app.test_client().post(
                    "/api/v1/weather-watch/refresh",
                    headers={"Authorization": "Bearer qa-only"}, json={"limit": 1},
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["status"], "HOLD_DISABLED")
        bootstrap.assert_not_called()
        db.assert_not_called()
        refresh.assert_not_called()

    def test_duplicate_never_calls_provider(self):
        conn=MagicMock(backend="postgres")
        conn.execute.return_value.rowcount=0
        conn.execute.return_value.fetchone.return_value={"status":"WEATHER_COMPLETED","weather_count":1,"weather_failed":0}
        refresh=MagicMock()
        result=run_tick(guarded_db(conn),refresh,clock=lambda:600)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"],"ALREADY_CLAIMED")
        refresh.assert_not_called()
        conn.commit.assert_called_once()

    def test_duplicate_incomplete_or_failed_never_reports_success(self):
        for receipt in ({"status":"STARTED"}, {"status":"WEATHER_DEGRADED"},
                        {"status":"HOLD_RECONCILE"}, {"status":"UNKNOWN"},
                        {"status":"WEATHER_COMPLETED"},
                        {"status":"WEATHER_COMPLETED","weather_count":4,"weather_failed":0},
                        {"status":"WEATHER_COMPLETED","weather_count":1,"weather_failed":1}, None):
            with self.subTest(receipt=receipt):
                conn=MagicMock(backend="postgres")
                conn.execute.return_value.rowcount=0
                conn.execute.return_value.fetchone.return_value=receipt
                refresh=MagicMock()
                result=run_tick(guarded_db(conn),refresh,clock=lambda:600)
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
        result=run_tick(guarded_db(conn),refresh,clock=lambda:600)
        self.assertEqual(result["status"],"WEATHER_COMPLETED")
        self.assertEqual(result["weather_count"],1)
        self.assertEqual(result["published"],0)
        self.assertEqual(conn.commit.call_count,2)

    def test_failure_is_not_success(self):
        conn=MagicMock(backend="postgres")
        conn.execute.return_value.rowcount=1
        result=run_tick(guarded_db(conn),MagicMock(side_effect=TimeoutError),clock=lambda:600)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"],"HOLD_RECONCILE")

    def test_no_sqlite_fallback(self):
        conn=MagicMock(backend="sqlite")
        refresh=MagicMock()
        with self.assertRaises(RuntimeError):
            run_tick(lambda:conn,refresh,clock=lambda:600)
        refresh.assert_not_called()
        conn.execute.assert_not_called()


    def test_stop_after_claim_does_not_start_provider(self):
        conn=MagicMock(backend="postgres")
        conn.execute.return_value.rowcount=1
        refresh=MagicMock()
        enabled=MagicMock(side_effect=[True,True,False])
        result=run_tick(guarded_db(conn),refresh,clock=lambda:600,enabled=enabled)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"],"HOLD_RECONCILE")
        refresh.assert_not_called()
        self.assertEqual(conn.commit.call_count,2)

    def test_stop_during_provider_keeps_observation_held(self):
        conn=MagicMock(backend="postgres")
        conn.execute.return_value.rowcount=1
        refresh=MagicMock(return_value={"ok":True,"count":1,"failed":0})
        enabled=MagicMock(side_effect=[True,True,True,False])
        result=run_tick(guarded_db(conn),refresh,clock=lambda:600,enabled=enabled)
        self.assertEqual(result["status"],"HOLD_RECONCILE")
        self.assertEqual(result["weather_count"],1)
        self.assertFalse(result["ok"])

    def test_invalid_clock_or_initial_stop_no_database_work(self):
        db=MagicMock()
        refresh=MagicMock()
        for stamp in (float("nan"),float("inf"),True,-1):
            with self.assertRaises(ValueError):
                run_tick(db,refresh,clock=lambda:stamp)
        self.assertEqual(run_tick(db,refresh,clock=lambda:600,enabled=lambda:False)["status"],"HOLD_DISABLED")
        db.assert_not_called()
        refresh.assert_not_called()


    def test_cross_slot_busy_does_not_claim_or_refresh(self):
        guard=MagicMock(backend="postgres")
        guard.execute.return_value.fetchone.return_value={"acquired":False}
        db=MagicMock(return_value=guard)
        refresh=MagicMock()
        result=run_tick(db,refresh,clock=lambda:900)
        self.assertEqual(result["status"],"HOLD_TICK_BUSY")
        self.assertFalse(result["ok"])
        db.assert_called_once()
        refresh.assert_not_called()
        guard.commit.assert_not_called()
        guard.close.assert_called_once()

    def test_weather_watch_stop_before_next_source_or_write(self):
        import app as hd
        from unittest.mock import patch
        c=MagicMock()
        rows=[{"id":1,"name":"QA fixture","lat":1.0,"lon":1.0,"updated_at":"qa"},
              {"id":2,"name":"QA fixture 2","lat":2.0,"lon":2.0,"updated_at":"qa"}]
        c.execute.return_value.fetchall.return_value=rows
        c.execute.return_value.rowcount=1
        with patch.object(hd,"db",return_value=c), patch.object(hd,"known_person_name",return_value=False), patch.object(hd.engine,"weather_provider",return_value=[] ) as provider:
            stopped=hd._refresh_weather_watch(2,enabled=MagicMock(side_effect=[True,False]))
        provider.assert_called_once()
        self.assertTrue(stopped["stopped"])
        self.assertFalse(stopped["ok"])
        self.assertEqual(stopped["count"],0)
        c.commit.assert_not_called()


    def test_manual_refresh_guard_and_stop(self):
        from vercel_automation_tick import run_watch_refresh
        guard=MagicMock(backend="postgres")
        guard.execute.return_value.fetchone.return_value={"acquired":False}
        db=MagicMock(return_value=guard)
        refresh=MagicMock()
        self.assertEqual(run_watch_refresh(db,refresh,enabled=lambda:True)["status"],"HOLD_TICK_BUSY")
        refresh.assert_not_called()
        guard.close.assert_called_once()
        db.reset_mock()
        self.assertEqual(run_watch_refresh(db,refresh,enabled=lambda:False)["status"],"HOLD_DISABLED")
        db.assert_not_called()
        guard.execute.return_value.fetchone.return_value={"acquired":True}
        refresh.return_value={"ok":True,"count":1,"failed":0}
        enabled=MagicMock(side_effect=[True,True,False])
        result=run_watch_refresh(db,refresh,enabled=enabled)
        self.assertEqual(result["status"],"HOLD_RECONCILE")
        self.assertFalse(result["ok"])
        self.assertEqual(result["count"],1)
        refresh.assert_called_once()

    def test_authenticated_manual_endpoint_obeys_global_stop(self):
        import app as hd
        from unittest.mock import patch
        with patch.dict(hd.os.environ,{"HDVIA_AUTOMATION_STOP":"1","HDVIA_WEATHER_WATCH_TOKEN":"qa-only","HDVIA_NATIVE_CRON_ENABLED":"0"}), patch.object(hd,"db") as db, patch.object(hd,"_refresh_weather_watch") as refresh:
            with hd.app.test_request_context("/api/v1/weather-watch/refresh",method="POST",headers={"Authorization":"Bearer qa-only"},json={"limit":1}):
                response,status=hd.weather_watch_refresh()
        self.assertEqual(status,503)
        self.assertEqual(response.get_json()["status"],"HOLD_DISABLED")
        db.assert_not_called()
        refresh.assert_not_called()


    def test_stopped_provider_cannot_be_counted_as_completed_after_resume(self):
        conn=MagicMock(backend="postgres")
        conn.execute.return_value.rowcount=1
        refresh=MagicMock(return_value={"ok":True,"count":1,"failed":0,"stopped":True})
        result=run_tick(guarded_db(conn),refresh,clock=lambda:600,enabled=lambda:True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"],"HOLD_RECONCILE")
        self.assertEqual(result["weather_count"],1)
