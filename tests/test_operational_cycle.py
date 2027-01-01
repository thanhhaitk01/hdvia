"""Exercise the actual workers without contacting any provider or modifying a database."""
import io
import json
import os
import runpy
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import campaign_rollover_worker as worker
import operational_cycle as op
from capacity_control import make_plan
from weather_tour_analysis import LOCAL


SHA = "a" * 40
RUN = worker.ANCHOR_RUN + 5


def forecast():
    today = datetime.now(LOCAL).date()
    rows = [dict(date=(today+timedelta(days=i)).isoformat(), code=1, rain=10,
                 wind=20, tmin=22, tmax=26) for i in range(7)]
    rows[0].update(code=95, rain=70, wind=30)
    rows[2].update(tmax=35)
    return rows


class ScheduledWeather(unittest.TestCase):
    def test_authenticated_watch_core_and_public_observation_boundary(self):
        import app as hd
        c = MagicMock()
        c.execute.return_value.fetchall.return_value = [
            dict(id=8, name="PRIVATE_PLACE", lat=16, lon=108, updated_at="initial")]
        c.execute.return_value.rowcount = 1
        with patch.object(hd, "db", return_value=c), patch.object(
                hd, "known_person_name", return_value=False), patch.object(
                hd.engine, "weather_provider", return_value=forecast()) as provider:
            result = hd._refresh_weather_watch(1)
        provider.assert_called_once()
        c.commit.assert_called_once()
        self.assertTrue(result["ok"])
        impact = result["updated"][0]["impact"]
        self.assertEqual(impact["attention_days"], 2)  # simultaneous hazards count once
        self.assertIn("trong nhà", " ".join(impact["advice"]))
        out = op.weather_observations(result, 1, verified=True)
        self.assertEqual(out["09"]["point_days_for_review"], 2)
        self.assertNotIn("PRIVATE", json.dumps(out))
        self.assertNotIn("advice", json.dumps(out))
        self.assertEqual(op.weather_observations(result, 1, verified=False)["26"]["status"],
                         "HOLD_RECONCILE")

    def test_unknown_forecast_and_unverified_counts_are_not_low_risk(self):
        data = forecast()
        data[1]["rain"] = False
        with self.assertRaises(ValueError):
            op.watch_impact(data)
        result = {"ok": True, "count": 0, "failed": 0, "updated": []}
        self.assertEqual(op.weather_observations(result, 3, verified=True)["09"]["status"],
                         "NO_POINTS_REFRESHED")
        result.update(count=1, updated=[{"days": 7}])
        self.assertEqual(op.weather_observations(result, 3, verified=True)["09"]["status"],
                         "HOLD_MISSING_IMPACT")

    def watch(self, limit, *, mismatch=False):
        env = dict(HDVIA_REQUIRE_EXACT_VERSION="1", GITHUB_SHA=SHA, GITHUB_RUN_ID=str(RUN),
                   HDVIA_SELF_UPDATE_URL="https://hdvia.vn", ACTIONS_ID_TOKEN_REQUEST_URL="unused",
                   ACTIONS_ID_TOKEN_REQUEST_TOKEN="unused")
        result = {"ok": True, "count": 1, "failed": 0, "updated": [
            {"name": "PRIVATE", "days": 7, "impact": op.watch_impact(forecast())}]}
        args = ["workflow_remote_refresh.py", "weather-watch", "/api/v1/weather-watch/refresh", str(limit)]
        with patch.dict(os.environ, env, clear=True), patch("sys.argv", args), \
                patch("sys.stdout", new_callable=io.StringIO) as log, \
                patch("urllib.request.urlopen") as identity, patch("workflow_resilience.save_state"), \
                patch("production_version_gate.verify", side_effect=ValueError if mismatch else None), \
                patch("workflow_resilience.call_json", return_value=dict(
                    ok=True, status="SUCCESS", response=result)) as post:
            identity.return_value.__enter__.return_value.read.return_value = b'{"value":"PRIVATE"}'
            with self.assertRaises(SystemExit) as code:
                runpy.run_path(str(worker.ROOT / args[0]), run_name="__main__")
        self.assertNotIn("PRIVATE", log.getvalue())
        evidence = json.loads(log.getvalue().splitlines()[0].split(" ", 1)[1])
        self.assertEqual((evidence["sha"], evidence["run_id"]), (SHA, RUN))
        self.assertFalse(evidence["release_authorized"])
        return code.exception.code, evidence["processes"], post

    def test_live_workflow_counts_version_and_budget(self):
        code, rows, post = self.watch(3)
        self.assertEqual((code, rows["09"]["status"]), (0, "IMPACT_REVIEWED"))
        self.assertEqual(post.call_args.args[3], {"expected_sha": SHA, "limit": 3})
        code, rows, post = self.watch(4)
        self.assertEqual((code, rows["23"]["status"]), (1, "HOLD_LIMIT"))
        post.assert_not_called()
        code, rows, post = self.watch(2, mismatch=True)
        self.assertEqual((code, rows["26"]["status"]), (1, "HOLD_RECONCILE"))
        post.assert_called_once()


class CampaignControls(unittest.TestCase):
    def test_bounded_read_recovery_never_accepts_newer_checkpoint(self):
        expired = subprocess.TimeoutExpired("gh", 30)
        fetch = Mock(side_effect=[expired, {"last_run": RUN-1}])
        self.assertEqual(op.resume_checkpoint(fetch, RUN), ({"last_run": RUN-1}, True))
        for bad in (RUN, RUN + 1, -1, True):
            with self.assertRaises(ValueError):
                op.resume_checkpoint(lambda _: {"last_run": bad}, RUN)
        for exc, times in [(expired, 2), (ValueError("invalid digest"), 1)]:
            read = Mock(side_effect=exc)
            with self.assertRaises(type(exc)):
                op.resume_checkpoint(read, RUN)
            self.assertEqual(read.call_count, times)

    def test_corrupted_final_checkpoint_read_is_not_reported_as_saved(self):
        with tempfile.TemporaryDirectory() as d, patch.object(worker, "STATE_PATH", Path(d)/"state.gz"), \
                patch.object(worker, "RECEIPTS_PATH", Path(d)/"receipts.json"), \
                patch.object(Path, "read_bytes", return_value=b"wrong"):
            with self.assertRaises(ValueError):
                worker.save(worker.empty_state(), [], confirm=True)

    def test_pair_only_throttles_same_development_sweep(self):
        family, cid = "b"*64, "c"*64
        state = dict(worker.empty_state(), scope_sha=SHA, snapshot="f"*64, masks={family: 1},
                     total=1, stage_progress=1, calibration_round=1, development_recheck=dict(
                         from_sha="d"*40, from_snapshot="f"*64, from_round=3,
                         targets={cid: [family, 0, "UNMAPPED", "PASS"]}, observed={cid: "GAP"}))
        worker.validate_state(state)
        self.assertEqual(op.development_batch(state, 8), 4)
        self.assertEqual(op.development_batch(state, 2), 2)
        observed = op.campaign_observations(state, SHA, RUN-1, False, make_plan(None, SHA, RUN, elapsed=1),
                                            0, "HOLD_CAPACITY_PROBE")
        self.assertEqual(observed["27"]["regressed"], 1)
        self.assertNotIn(cid, json.dumps(observed))
        state["development_recheck"]["observed"][cid] = "PASS"
        self.assertEqual(op.development_batch(state, 8), 8)
        observed = op.campaign_observations(state, "b"*40, RUN-1, False,
                                            make_plan(None, "b"*40, RUN, elapsed=1),
                                            0, "HOLD_CAPACITY_PROBE")
        self.assertEqual(observed["27"]["status"], "HOLD_OTHER_RELEASE")

    def test_worker_hold_and_wait_do_not_erase_progress_or_counts(self):
        previous = dict(worker.empty_state(), last_run=RUN-1, scope_sha=SHA, snapshot="f"*64,
                        total=1, stage_progress=1, masks={"b"*64: 1})
        env = dict(GITHUB_REPOSITORY=worker.REPO, GITHUB_REF="refs/heads/main",
                   GITHUB_SHA=SHA, GITHUB_RUN_ID=str(RUN))
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, env, clear=True), \
                patch.object(worker, "STATE_PATH", Path(d)/"state.gz"), \
                patch.object(worker, "RECEIPTS_PATH", Path(d)/"receipts.json"), \
                patch.object(worker, "CAPACITY_PATH", Path(d)/"capacity.json"), \
                patch.object(worker, "restore", return_value=previous), \
                patch.object(worker, "verify", return_value=True), \
                patch.object(worker, "token", return_value="PRIVATE"), \
                patch.object(worker, "call_json", return_value={"ok": False}) as post, \
                patch("sys.stdout", new_callable=io.StringIO) as log:
            worker.main()
            os.environ["GITHUB_RUN_ID"] = str(RUN + 1)
            worker.main()
            self.assertEqual(previous["total"], 1)
            self.assertEqual(post.call_count, 2)  # capacity samples only
        self.assertNotIn("PRIVATE", log.getvalue())
        output = [json.loads(s.split(" ", 1)[1])["processes"] for s in log.getvalue().splitlines()
                  if s.startswith("HDVIA_OPERATIONAL_CYCLE ")]
        self.assertEqual(output[0]["21"]["status"], "HOLD_CAPACITY_PROBE")
        self.assertEqual(output[1]["21"]["status"], "WATCHDOG_WAIT")
        self.assertEqual(output[1]["21"]["reason"], "HOLD_CAPACITY_PROBE")
        self.assertEqual(output[1]["24"]["previous_run"], RUN)
        self.assertEqual(output[1]["23"]["batch_limit"], 0)
        self.assertEqual(output[1]["28"]["status"], "DEFER_UNTIL_CAPACITY_RECOVERS")
