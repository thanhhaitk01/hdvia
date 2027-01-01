"""Exercise the live routes locally with a synthetic view and an isolated queue."""
import json
import os
from unittest.mock import patch
import time

import app as hd
from qa.shared_review_worker import valid_review
from test_shared_evidence_worker import setup, SHA, OTHER
from test_adaptive_training_engine import claim
from vercel_process_routing import routing_report

PATH = "/api/v1/self-update/run"


def post(mode="shared_review", **params):
    body = {"mode": mode, "limit": 2, "expected_sha": SHA, **params}
    with hd.app.test_request_context(PATH, method="POST", json=body,
                                     headers={"Authorization":"Bearer fixture"}):
        return hd.app.make_response(hd.self_update_run())


def test_new_lanes_fail_closed_before_work():
    with patch.dict(os.environ, {"VERCEL_GIT_COMMIT_SHA": SHA,
                                  "HDVIA_SELF_UPDATE_CRON_TOKEN": "fixture"}):
        for mode in ("shared_review","catalog_review"):
            assert post(mode).status_code == 403
    with patch.dict(os.environ, {"VERCEL_GIT_COMMIT_SHA": SHA, "HDVIA_AUTOMATION_STOP":"1",
                                  "HDVIA_SELF_UPDATE_CRON_TOKEN": ""}), \
         patch.object(hd, "verify_self_update_oidc", return_value=True) as verify, \
         patch.object(hd, "db") as db:
        for mode in ("shared_review","catalog_review"):
            assert post(mode,expected_sha=OTHER).status_code == 409
            assert post(mode).status_code == 503
            verify.assert_called_with("fixture",expected_sha=SHA)
        db.assert_not_called()


def test_signed_review_checkpoint_is_version_bound(tmp_path):
    db = setup(tmp_path)
    rows = tuple(json.dumps(claim(i,"fixture:"+str(i))) for i in range(10))
    env = {"VERCEL_ENV":"production","HDVIA_PRODUCTION_LEDGER_READ":"1","VERCEL_GIT_COMMIT_SHA":SHA,
           "HDVIA_PUBLISHED_COGNITION":"1","HDVIA_AI_AUTO_ENRICH":"0", "HDVIA_AUTOMATION_STOP":"0",
           "HDVIA_SELF_UPDATE_CRON_TOKEN":"", "HDVIA_AUTO_KNOWLEDGE_ENRICH":"1"}
    with patch.dict(os.environ,env), patch.object(hd,"db",db), \
         patch.object(hd,"verify_self_update_oidc",return_value=True), \
         patch("production_knowledge_reader.production_snapshot",return_value=rows):
        assert post(limit=True).status_code == 400
        receipt = post().get_json()
        assert valid_review(receipt,SHA,2), receipt
        assert receipt["count"] == 2
        replay = post().get_json()
        assert valid_review(replay,SHA,2) and replay["count"] == 0
        assert not valid_review({**receipt,"answer":"not allowed"}, SHA,2)
        assert not valid_review({**receipt,"publication_authorized":True},SHA,2)
        page = post("catalog_review",offset=0,limit=20).get_json()
        assert page["evaluated"] == page["not_requested"] + page["ledger_reads"] == 20
        assert page["training_credit"] is False and "fixture:" not in str(page)
        from vercel_process_routing import shared_receipt
        current = shared_receipt(db,env)
        assert current == receipt
        with patch.dict(os.environ,{"VERCEL_GIT_COMMIT_SHA":OTHER}):
            assert shared_receipt(db,env) is None
        native = {"state":"NO_TICK_RECEIPT","latest":None}
        report = routing_report(env,native,shared=current)
        assert report["routes"]["GITHUB_SHARED_REVIEW"] == 7
        assert not report["all_processes_running"]
        assert "01" not in report["supervision"]["unobserved_processes"]
        assert not routing_report(env,native,shared={"slot":0})["shared_review_fresh"]
        assert not routing_report(env,native,shared={**current,"sha": OTHER})["shared_review_fresh"]
        stale=routing_report(env,native,shared=current,clock=lambda:time.time()+7200)
        assert stale["routes"]["HOLD_SHARED_LEDGER"] == 7
        with patch("production_knowledge_reader.production_snapshot",return_value=()):
            assert post().status_code == 503
