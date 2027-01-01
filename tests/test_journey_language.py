"""Offline English presentation must never replace the grounded source."""
from copy import deepcopy
from unittest.mock import patch

from journey_language import english_summary
from journey_workspace_view import workspace_view


def schedule():
    return {"answer": "Lịch trình mẫu từ Huế đi Hội An.", "intent": "ITINERARY",
            "days": [{"day": 1, "places": ["Huế", "Hội An"], "distance_km": 999,
                      "estimated_drive_minutes": 888, "routing_confidence": "LIVE"}],
            "operations": {"kind": "SUPPLIED_TOUR",
                "issues": [{"day": 1, "severity": "HIGH", "code": "ROAD_WINDOW_REVIEW"}],
                "days": [{"day": 1, "date": "2099-01-02", "places": ["Huế", "Hội An"],
                          "transfer_segments": [{"origin": "Huế", "destination": "Hội An",
                           "modes": ["ROAD"], "provider_state": "CACHE", "choice": False,
                           "status": "ROAD_ESTIMATE_AVAILABLE", "distance_km": 117.2, "duration_minutes": 150}]}]},
            "weather_impact": [{"day": 1, "official_messages": ["Cảnh báo giả lập."]}]}


def test_supplied_schedule_preserves_official_wording_and_never_collapses_legs():
    original = schedule()
    result = deepcopy(original)
    summary = english_summary(result, workspace_view(result))
    assert result == original
    for token in ("Partial translation", "Official alerts", "Cảnh báo giả lập.", "Day 1 (2099-01-02)",
                  "Huế · Hội An", "cached road estimate, 117.2 km, 150 min", "exceeds the available time"):
        assert token in summary
    assert "999" not in summary and "888" not in summary
    leg = result["operations"]["days"][0]["transfer_segments"][0]
    for override in ({"choice": True}, {"modes": ["RAIL"]}, {"provider_state": "STALE"},
                     {"distance_km": True}, {"duration_minutes": -5}, {"status": "ENDPOINTS_REQUIRED"}):
        leg.update(original["operations"]["days"][0]["transfer_segments"][0])
        leg.update(override)
        assert "117.2" not in english_summary(result, workspace_view(result))


def test_archived_summary_does_not_promote_historical_alerts_or_estimates():
    result = schedule()
    summary = english_summary(result, workspace_view(result), archived=True)
    assert "Saved analysis" in summary and "saved analysis includes official alerts" in summary
    assert "Cảnh báo giả lập" not in summary and "117.2" not in summary


def test_proposal_keeps_risk_uncertainty_and_estimate_basis():
    result = {"risk_map": {"Huế": {"level": "HIGH"}, "Hội An": {}},
              "days": [{"day": 1, "places": ["Huế", "Hội An"], "distance_km": 101,
                        "estimated_drive_minutes": 134, "routing_confidence": "ESTIMATE"}]}
    summary = english_summary(result, workspace_view(result))
    assert "Risk at Huế — high" in summary and "Hội An — not assessed" in summary
    assert "straight-line distance" in summary and "101 km" in summary
    result["pending_clarification"] = True
    assert "101 km" not in english_summary(result, workspace_view(result))


def test_chat_selects_english_only_on_request_and_preserves_source_and_token():
    import app as hd
    original = schedule()
    for language in ("vi", "en", "fr", {}, None):
        with hd.app.test_request_context("/api/v1/conversation", method="POST",
                                         json={"response_language": language}):
            result = hd._conversation_reply("Lịch", deepcopy(original), 1, "opaque", True).get_json()
            assert result["context_token"] == "opaque" and result["result"]["answer"] == original["answer"]
            if language == "en":
                assert result["answer"].endswith(original["answer"])
                assert result["partial_translation"] and "English summary" in result["answer"]
            else:
                assert result["answer"] == original["answer"] and "partial_translation" not in result


def test_restricted_prose_cannot_leak_into_english_summary():
    import app as hd
    value = schedule()
    value["knowledge_evidence"] = [{"status": "REVOKED"}]
    with hd.app.test_request_context("/api/v1/conversation", method="POST", json={"response_language": "en"}):
        result = hd._conversation_reply("Lịch", value, 1, "opaque", True).get_json()
    assert "English translation is unavailable" in result["answer"]
    assert "Huế" not in result["answer"] and not result["context_token"]
    assert "đối chiếu lại nguồn" in result["answer"]


def test_journey_api_preserves_structured_source():
    import app as hd
    original = schedule()
    view = hd.journey_api.__wrapped__.__wrapped__
    with (hd.app.test_request_context("/api/v1/journey/analyze", method="POST", json={"lang": "en"}),
          patch.object(hd, "_safe_journey_analyze", return_value=(original, None)),
          patch.object(hd, "current_user", return_value={"id": 1}), patch.object(hd, "log")):
        result = view().get_json()
    assert "Partial translation" in result["answer"] and result["answer"].endswith(original["answer"])
    assert result["operations"] == original["operations"] and original == schedule()

def test_unknown_risk_and_official_alerts_are_never_rendered_as_reassurance():
    result = {"days": [{"day": 1, "places": ["Huế"]}]}
    assert "Risk information is incomplete" in english_summary(result, workspace_view(result))
    result["risk_map"] = {"Huế": {"level": "LOW"}}
    result["weather_impact"] = [{"day": 1, "forecast_missing_places": ["Huế"],
                                 "official_messages": ["Cảnh báo kiểm thử."]}]
    summary = english_summary(result, workspace_view(result))
    assert "Forecast coverage is incomplete" in summary and "Cảnh báo kiểm thử." in summary
    assert "— low" not in summary
