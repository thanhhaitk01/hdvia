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


def test_generated_trip_calendar_matches_html_chat_and_exact_forecasts():
    from flask import Flask, render_template
    from pathlib import Path
    from journey_workspace_view import workspace_view

    template_app = Flask(__name__, template_folder=str(Path(__file__).resolve().parents[1] / "templates"))
    template_app.secret_key = "isolated-template"
    source = {"title": "Tuyến đầu năm", "start_date": "2026-12-31",
              "days": [{"day": n, "places": ["Huế"]} for n in (1, 2, 8)],
              "places": [{"name": "Huế"}],
              "weather": {"Huế": [{"date": "2026-12-30", "condition": "WRONG_DAY"},
                                   {"date": "2027-01-01", "condition": "DAY_TWO"},
                                   {"date": "2026-12-31", "condition": "DAY_ONE"}]}}
    projected = hd._journey_for_display(source)
    assert [day["visit_date"] for day in projected["days"]] == ["2026-12-31", "2027-01-01", "2027-01-07"]
    assert all("visit_date" not in day for day in source["days"])
    with template_app.test_request_context("/journey"):
        html = render_template("journey.html", result=projected, workspace_data=workspace_view(source, 1),
                               user={"name": "QA", "role": "GUIDE"}, version="test", csrf_token="local")
    days = html.split('class="journey-day-intel"')[1:]
    assert len(days) == 3
    assert "DAY_ONE" in days[0] and "WRONG_DAY" not in days[0] and "DAY_TWO" not in days[0]
    assert "DAY_TWO" in days[1] and "DAY_ONE" not in days[1] and "2027-01-01" in days[1]
    assert "weather-destination-card" not in days[2]
    assert "2027-01-07" in days[2]
    with hd.app.test_request_context("/"):
        payload = hd._conversation_reply("tour", source, 1, "", True).get_json()
        assert payload["result"]["days"] == projected["days"]


def test_reopen_generated_trip_keeps_dates_but_discards_provider_observations():
    snapshot = {"start_date": "2026-12-31", "days": [{"day": 2, "places": ["Huế"], "distance_km": 90}],
                "risk_map": {"Huế": {"level": "LOW"}}, "weather": {"Huế": [{"rain": 0}]}}
    conn = Mock()
    conn.execute.return_value.fetchone.return_value = {
        "result_json": json.dumps(snapshot), "title": "Đầu năm", "itinerary": "Ngày 2: Huế"}
    with hd.app.test_request_context("/hanh-trinh?saved=10"), ExitStack() as ctx:
        for name, value in (("db", conn), ("current_user", {"id": 4}), ("page_location", ("/hanh-trinh", {})),
                            ("issue_context", "local"), ("answer_reliability_notice", "")):
            ctx.enter_context(patch.object(hd, name, return_value=value))
        render = ctx.enter_context(patch.object(hd, "render_template", return_value="ok"))
        analyze = ctx.enter_context(patch.object(hd, "_safe_journey_analyze"))
        assert unwrap(hd.journey)().status_code == 200
        analyze.assert_not_called()
        shown = render.call_args.kwargs["result"]
        assert shown["days"] == [{"day": 2, "places": ["Huế"], "visit_date": "2027-01-01"}]
        assert "weather" not in shown and "risk_map" not in shown


def test_display_does_not_guess_missing_or_override_supplied_dates():
    supplied = {"start_date": "2026-12-31", "operations": {"kind": "SUPPLIED_TOUR"},
                "days": [{"day": 2}]}
    assert hd._journey_for_display(supplied) == supplied
    for value in (None, "2026-02-30", "9999-12-31"):
        result = {"start_date": value, "days": [{"day": 2}, {"day": 0}, {"day": True}]}
        assert not any(day.get("visit_date") for day in hd._journey_for_display(result)["days"])


def test_analysis_keeps_degraded_routing_and_does_not_count_empty_weather_days():
    raw = {"title": "Huế", "places": [{"name": "Huế"}], "days": [{"day": 1}],
           "weather": {"Huế": [{"provider_state": "ERROR", "rain": 0}]},
           "external_data_state": "MIXED_DEGRADED"}
    with hd.app.test_request_context("/"), ExitStack() as ctx:
        for obj, attr, value in ((hd.engine, "analyze", raw), (hd.data_core_bridge, "enrich_journey", raw),
                                 (hd, "_destination_context_for_places", []), (hd, "enrich_tourism_depth", raw),
                                 (hd, "build_unified_view", {}), (hd.hdvia21_orchestrator, "plan_user_query", {}),
                                 (hd, "_refresh_tour_briefing", None), (hd, "_register_weather_watch", None)):
            ctx.enter_context(patch.object(obj, attr, return_value=value))
        result, error = hd._safe_journey_analyze("Huế", "Ngày 1: Huế", quick_plan=True)
    assert not error
    plan = result["journey_intelligence_24"]
    assert plan["external_data_state"] == "MIXED_DEGRADED" and plan["degraded"]
    assert plan["weather_checked"] is False
    assert plan["ranked_stops"][0]["weather_days"] == 0
    assert plan["ranked_stops"][0]["weather_score"] == 0
