import json

import pytest
from flask import Response

from qa import performance_probe as probe


def test_required_itinerary_requires_all_days_and_order():
    def response(result, answer="3 ngày/chặng, 3 điểm.\n**Lộ trình:** Huế → Đà Nẵng → Hội An."):
        body = {"ok": True, "answer": answer, "result": result}
        return Response(json.dumps(body), status=200, content_type="application/json")

    days = [
        {"day": number, "places": [stop]}
        for number, stop in enumerate(probe.EXPECTED_ITINERARY, 1)
    ]
    assert probe.conversation_outcome(response({}), expected_stops=probe.EXPECTED_ITINERARY) == "EMPTY_RESULT"
    assert probe.conversation_outcome(response({"days": days[::-1]}), expected_stops=probe.EXPECTED_ITINERARY) == "INCOMPLETE_ITINERARY"
    assert probe.conversation_outcome(response({"days": days}), expected_stops=probe.EXPECTED_ITINERARY) == "OK"

    for extra in ("Hà Nội", "Đà Nẵng"):
        extra_days = [{**days[0], "places": [extra, "Huế"]}, *days[1:]]
        assert probe.conversation_outcome(response({"days": extra_days}), expected_stops=probe.EXPECTED_ITINERARY) == "INCOMPLETE_ITINERARY"
    assert probe.conversation_outcome(response({"days": {"1": days[0]}}), expected_stops=probe.EXPECTED_ITINERARY) == "INCOMPLETE_ITINERARY"
    places = [{"name": name} for name in ("Hà Nội", *probe.EXPECTED_ITINERARY)]
    assert probe.conversation_outcome(response({"days": days, "places": places}), expected_stops=probe.EXPECTED_ITINERARY) == "INCOMPLETE_ITINERARY"
    for answer in ("Chưa có đủ dữ liệu để lập hành trình.",
                   "3 ngày/chặng, 3 điểm.\n**Lộ trình:** Đà Nẵng → Huế → Hội An."):
        assert probe.conversation_outcome(response({"days": days}, answer), expected_stops=probe.EXPECTED_ITINERARY) == "INCONSISTENT_ANSWER"


def test_cli_fails_on_empty_required_result_and_preserves_report(tmp_path, monkeypatch):
    measurements = {
        name: {"n": 3, "outcomes": {"OK": 3}}
        for name, _, _ in probe.QUERIES
    }
    measurements["itinerary"] = {"n": 3, "outcomes": {"EMPTY_RESULT": 3}}
    result = {"conversation": measurements}
    result["required_conversation_failures"] = probe.required_conversation_failures(result)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(probe, "run", lambda: result)

    with pytest.raises(SystemExit, match="unusable results"):
        probe.main()

    report = json.loads((tmp_path / "performance-evidence" / "report.json").read_text())
    assert report["required_conversation_failures"] == {"itinerary": {"EMPTY_RESULT": 3}}
