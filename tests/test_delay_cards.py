"""The trial and authenticated chat must share one timing calculation."""
from copy import deepcopy

import pytest
from tests.test_conversation_issue59 import chat
from journey_delay_view import sample_legs, preview_scenario, delay_cards


def supplied():
    legs = sample_legs()
    for leg in legs:
        leg["provider_state"] = "CACHE"
        leg["distance_km"] = 42.5
    return {"operations": {"kind": "SUPPLIED_TOUR","issues": [],
                           "days": [{"day": 2, "transfer_segments": legs}]}}


def test_first_leg_delay_absorbed_then_propagated_without_rewriting_schedule():
    result = supplied()
    before = deepcopy(result)
    card, = delay_cards(result)
    assert result == before
    assert card["day"] == 2 and card["sample"] is False
    same, short, long = card["cases"]
    assert [s["arrival"] for s in same["legs"]] == ["08:20", "09:30", "10:50"]
    assert [s["late_start"] for s in short["legs"]] == [0, 5, 0]
    assert [s["overrun"] for s in long["legs"]] == [25, 20, 10]
    assert long["legs"][-1]["arrival"] == "11:05"
    assert long["legs"][-1]["late_start"] == 15
    assert not any(key in str(card) for key in ("entity_id", "source_text","provider_state"))


@pytest.mark.parametrize("changes", [{"time_scope":"SHARED_EVENT_WINDOW"}, {"provider_state":"STALE"},
    {"modes":["RAIL"]}, {"choice":True}, {"duration_minutes": True}, {"status":"ENDPOINTS_REQUIRED"},
    {"origin_entity_id": None, "destination_entity_id": None}, {"event_index":5}, {"end":"00:05"}])
def test_non_contiguous_or_uncertain_chain_is_omitted(changes):
    result = supplied()
    result["operations"]["days"][0]["transfer_segments"][1].update(changes)
    assert delay_cards(result) == []


def test_unresolved_and_synthetic_data_never_become_live():
    assert preview_scenario()["sample"]
    result = supplied()
    assert not delay_cards({**result, "pending_clarification": True})
    result["operations"]["days"][0]["transfer_segments"] = sample_legs()
    assert not delay_cards(result)
    for code in ("TIME_SEQUENCE_REVIEW", "TIME_OVERLAP", "DUPLICATE_DAY_REVIEW"):
        result = supplied()
        result["operations"]["issues"].append({"day": 2, "code": code})
        assert not delay_cards(result)


def test_real_chat_archive_and_missing_evidence(chat):
    hd, _ = chat
    with hd.app.test_request_context("/api/v1/conversation", method="POST", json={}):
        result = supplied()
        def reply(**kw):
            return hd._conversation_reply("Lịch",result,1,"x",True,**kw).get_json()
        assert len(reply()["delay_cards"]) == 1
        assert "delay_cards" not in reply(archived=True)
        assert "delay_cards" not in reply(error="failed")
        result["knowledge_evidence"] = [{"status":"REVOKED"}]
        assert "delay_cards" not in reply()


def test_preview_route_is_read_only_and_never_exposed_in_production(chat,monkeypatch):
    hd, _ = chat
    c = hd.app.test_client()
    monkeypatch.setattr(hd, "database_url", lambda: "configured")
    with monkeypatch.context() as m:
        m.setenv("VERCEL_ENV","production")
        assert c.get("/thu-nghiem/tour").status_code == 404
        assert "/thu-nghiem/tour" not in c.get("/").get_data(as_text=True)
    monkeypatch.setenv("VERCEL_ENV","preview")
    assert "/thu-nghiem/tour" in c.get("/").get_data(as_text=True)
    for delay, arrival in [(0,"10:50"),(15,"10:50"),(30,"11:05")]:
        r=c.get(f"/thu-nghiem/tour?tre={delay}")
        assert r.status_code == 200 and r.cache_control.no_store
        assert r.headers["X-Robots-Tag"]=="noindex"
        assert f'data-arrival="{arrival}"' in r.get_data(as_text=True)
    for query in ("tre=45", "tre=15&tre=0", "tre=-1", "q=private"):
        assert c.get("/thu-nghiem/tour?"+query).status_code == 400
    assert c.post("/thu-nghiem/tour").status_code == 405
    assert c.get("/hanh-trinh").status_code == 302


def test_signed_in_conversation_uses_timed_english_transfers(chat):
    from unittest.mock import patch
    _, user = chat
    _, post = user("english")
    from journey_engine.engine import OPEN_API_ADAPTER
    msg="""Departure date: 2099-04-15
Day 1: Hue
1:00 PM to 2:30 PM: Private car transfer from Hue to Da Nang
2:30 PM to 4:00 PM: Coach transfer from Da Nang to Hoi An"""
    with patch.object(OPEN_API_ADAPTER, "route", return_value={
        "ok": True, "freshness": {"state": "CACHE"},
        "data": {"routes": [{"distance": 45000, "duration": 4800}]}
    }) as route:
        r = post(msg)
    assert route.call_count == 2
    assert r["original_itinerary"] == msg
    card, = r["delay_cards"]
    assert not card["sample"]
    assert card["cases"][0]["legs"][0]["start"] == "13:00"
    assert [case["legs"][-1]["arrival"] for case in card["cases"]] == ["15:50", "15:55", "16:10"]
    assert card["cases"][2]["legs"][-1]["overrun"] == 10
