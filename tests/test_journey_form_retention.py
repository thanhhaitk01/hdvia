"""Tests for the explicit dated form, its saved payload and concurrent self-removal."""
from contextlib import ExitStack
from inspect import unwrap
import json
import sqlite3
from unittest.mock import Mock, patch

import app as hd


def test_explicit_form_saves_analyzed_context_without_second_enrichment():
    user = {"id": 4, "session_version": 1}
    result = {"title":"Tuyến thử", "days":[{"day":1}], "places":[{"name":"Huế"}],
              "destination_context":[{"name":"Huế","knowledge_status":"CURATED",
                                      "place_intelligence":{"version":"test"},"travel_brain":{"version":"test"}}]}
    expected = json.loads(json.dumps(result))
    form = {"itinerary":"Ngày 1: Huế", "start_date":"2026-12-23", "title":"Tuyến thử"}
    conn = Mock()
    conn.backend = "sqlite"
    conn.execute.return_value.lastrowid = 15
    conn.execute.return_value.fetchone.return_value = user
    with hd.app.test_request_context("/hanh-trinh", method="POST", data=form), ExitStack() as ctx:
        def replace(name, value):
            return ctx.enter_context(patch.object(hd, name, return_value=value))
        replace("db",conn)
        replace("require_csrf",True)
        replace("current_user", user)
        replace("log",None)
        replace("page_location",("/hanh-trinh",{}))
        replace("workspace_view",{})
        replace("issue_context","local")
        replace("answer_reliability_notice","")
        analyze = replace("_safe_journey_analyze",(result,None))
        resolve = replace("_destination_context_for_places",[])
        render = replace("render_template","ok")
        response = unwrap(hd.journey)()
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        analyze.assert_called_once_with(form["title"], form["itinerary"], start_date=form["start_date"])
        resolve.assert_not_called()
        writes=[c.args[1] for c in conn.execute.call_args_list if "INSERT INTO journeys" in c.args[0]]
        assert len(writes)==1 and json.loads(writes[0][3])==expected
        assert render.call_args.kwargs["result"]==expected
        conn.close.assert_called_once()


def test_late_save_rechecks_status_and_session_inside_transaction():
    with sqlite3.connect(":memory:") as conn:
        conn.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,status TEXT,session_version INTEGER)")
        conn.execute("INSERT INTO users VALUES(1,'ACTIVE',2)")
        conn.commit()
        assert hd._lock_journey_owner(conn, 1, 2)
        assert conn.in_transaction
        conn.rollback()
        assert not hd._lock_journey_owner(conn, 1, 1)
        conn.rollback()
        conn.execute("UPDATE users SET status='DELETED'")
        conn.commit()
        assert not hd._lock_journey_owner(conn, 1, 2)
        conn.rollback()


def test_missing_trigger_cannot_claim_cleanup():
    conn=Mock(backend="postgres")
    conn.execute.return_value.fetchone.return_value=None
    try:
        hd._require_journey_cleanup(conn)
    except hd.JourneyCleanupUnavailable:
        return
    raise AssertionError("unmigrated PostgreSQL must not report deletion")


def test_postgres_cleanup_permission_only_inside_current_transaction():
    conn = Mock(backend="postgres")
    conn.execute.return_value.fetchone.return_value=(1,)
    hd._require_journey_cleanup(conn)
    conn.execute.assert_called_with("SELECT pg_catalog.set_config('hdvia.purge_self_journeys', 'v1', true)")
