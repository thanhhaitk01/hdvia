"""Regression for actual answer gaps found in Self-QA run 451.

Synthetic routing payloads only; no live provider or publication.
"""
import pytest
from conversation_engine import ConversationIntelligenceEngine, _legacy_detail_gaps
from api_adapters import OPEN_API_ADAPTER
from geo_temporal_intelligence import alternative_route_options, route_payload
from self_qa_loop import evaluate_case

QUERY = "Nếu tuyến từ Đà Nẵng đến Hội An bị ùn tắc hoặc thời tiết xấu, lộ trình hoặc tuyến thay thế nào phù hợp?"


def road(via, summary="Đường thử nghiệm"):
    return {"distance": 30000, "duration": 2400,
            "geometry": {"type": "LineString",
                         "coordinates": [[108.2, 16.05], via, [108.33, 15.88]]},
            "legs": [{"summary": summary}]}


def envelope(routes):
    return {"ok": True, "status_code": 200, "provider": "osrm",
            "freshness": {"state": "LIVE"}, "data": {"code": "Ok", "routes": routes}}


def test_route_provider_envelope_and_duplicate_guard():
    a = road([108.3, 15.98])
    b = road([108.31, 15.96])
    assert route_payload(envelope([a]))["routes"] == [a]
    assert len(alternative_route_options(envelope([a, a, b]))) == 2
    assert alternative_route_options({"ok": False, "data": envelope([a])["data"]}) == []
    assert alternative_route_options(envelope([{**a, "distance": float("nan")}])) == []
    assert alternative_route_options(envelope([{**a, "geometry": {"type": "LineString", "coordinates": [[181, 16], [108, 16]]}}])) == []


@pytest.mark.parametrize("routes,status", [
    ([], "UNKNOWN"),
    ([road([108.3, 15.98])], "PARTIAL"),
    ([road([108.3, 15.98]), road([108.31, 15.96], "Đường thử nghiệm 2")], "LIVE"),
])
def test_alternative_answer_never_substitutes_attractions(monkeypatch, routes, status):
    engine = ConversationIntelligenceEngine()
    points = [{"name": "Đà Nẵng", "lat": 16.05, "lon": 108.2},
              {"name": "Hội An", "lat": 15.88, "lon": 108.33}]
    monkeypatch.setattr(engine, "_coordinates_for_place", lambda p: (p["lat"], p["lon"]))
    calls = []
    def route(coords, *, alternatives=False):
        calls.append((coords, alternatives))
        return envelope(routes)
    monkeypatch.setattr(OPEN_API_ADAPTER, "route", route)
    result = engine._alternative_route_answer(QUERY, ["ROUTE", "WEATHER"], points)
    assert calls == [("108.2,16.05;108.33,15.88", True)]
    assert result["data_status"] == status
    assert "Bà Nà Hills" not in result["answer"]
    assert "không xác nhận tình trạng ùn tắc" in result["answer"]
    if status != "LIVE":
        assert not evaluate_case(QUERY, "ROUTE", result)["ok"]


def test_explicit_alternative_routing_and_normal_plan_b():
    engine = ConversationIntelligenceEngine()
    assert engine._primary_intent(QUERY, ["WEATHER", "ROUTE", "PLAN_B"]) == "ROUTE"
    q = "Nếu trời mưa ở Huế thì Plan B là gì?"
    assert engine._primary_intent(q, ["WEATHER", "PLAN_B"]) == "PLAN_B"


def test_legacy_detail_is_not_certified():
    assert _legacy_detail_gaps("Nguồn gốc và cách thưởng thức các món đặc trưng tại Đà Nẵng như thế nào?", "FOOD") == ["nguồn gốc từng món", "cách thưởng thức từng món"]
    assert _legacy_detail_gaps("Các mốc hình thành và biến đổi quan trọng của Hội An là gì?", "HISTORY")
    assert not _legacy_detail_gaps("Đà Nẵng có món ăn nào đặc trưng?", "FOOD")
    result = {"intent": "FOOD", "data_status": "PARTIAL", "places": [{"name": "Đà Nẵng"}],
              "answer": "Ẩm thực Đà Nẵng gồm 5 món ăn đặc trưng.",
              "answer_scope_gaps": ["nguồn gốc từng món"]}
    assert "knowledge_gap_declared" in evaluate_case("Nguồn gốc món ăn Đà Nẵng?", "FOOD", result)["failures"]


def test_alternative_transport_stays_in_existing_cache_and_budget(monkeypatch):
    from api_adapters import OpenAPIAdapter
    import api_adapters
    import public_apis
    from public_apis import PublicProvider
    captured = []
    def fetch(self, path, params, **kwargs):
        captured.append((path, params, kwargs))
        return envelope([road([108.3, 15.98])])
    monkeypatch.setattr(PublicProvider, "get", fetch)
    monkeypatch.setattr(api_adapters, "osrm_route", public_apis.route)
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", "https://reviewed-router.example.invalid")
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_PROFILES", "driving")
    adapter = OpenAPIAdapter()
    adapter.live_routing = True
    adapter.cache_ttls["route"] = 600
    coords = "108.2,16.05;108.33,15.88"
    adapter.route(coords)
    adapter.route(coords, alternatives=True)
    adapter.route(coords, alternatives=True)
    assert len(captured) == 2
    assert "alternatives" not in captured[0][1]
    assert captured[1][1]["alternatives"] == "true"
    assert captured[1][2]["max_attempts"] == 1
    assert captured[1][2]["follow_redirects"] is False
    monkeypatch.delenv("HDVIA_OSRM_REVIEWED_BASE_URL")
    assert adapter.route(coords, alternatives=True)["disabled"] is True
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", "https://replacement-router.example.invalid")
    assert adapter.route(coords, alternatives=True)["freshness"]["state"] == "LIVE"
    assert len(captured) == 3
    adapter.live_routing = False
    assert not adapter.route(coords, alternatives=True)["ok"]

def test_missing_specialist_answer_is_scoped_without_repeating_administration():
    from conversation_engine import _missing_subject_lines
    place = {"name": "Tỉnh An Giang", "province": "Tỉnh An Giang",
             "region": "Đồng bằng sông Cửu Long"}
    answer = " ".join(_missing_subject_lines(place, "RELIGION", "Tôn giáo tại An Giang?"))
    assert "tôn giáo và tín ngưỡng tại Tỉnh An Giang" in answer
    assert "thuộc Tỉnh An Giang" not in answer
    assert "Đồng bằng sông Cửu Long" not in answer
    assert "Chưa có thông tin chi tiết" in answer
    assert "Tỉnh An Giang thuộc vùng Đồng bằng sông Cửu Long." in _missing_subject_lines(place, "GEOGRAPHY", "An Giang ở đâu?")
    assert "Hội An thuộc Quảng Nam (Miền Trung)." in _missing_subject_lines(
        {"name": "Hội An", "province": "Quảng Nam", "region": "Miền Trung"}, "GEOGRAPHY", "Hội An ở đâu?")


def test_risk_scope_keeps_weather_journey_and_official_regulation():
    engine = ConversationIntelligenceEngine()
    points = [{"name": "Đà Nẵng"}, {"name": "Hội An"}]
    scope = engine._answer_scope("RISK", points, "Cảnh báo an toàn")
    assert set(scope["data_needs"]) == {"alerts_live", "weather_live", "journey_engine", "official_regulation"}
    assert scope["places"] == ["Đà Nẵng", "Hội An"]
    assert scope["no_unrelated_expansion"] is True


def test_catalog_background_does_not_count_missing_or_unrelated_data_as_knowledge():
    from conversation_engine import _catalog_background_lines
    points = [{"name": "Huế", "catalog": {"food": "Bún bò là một món đặc trưng."}},
              {"name": "Đà Nẵng", "catalog": {"overview": "Thành phố ven biển."}}]
    lines, status = _catalog_background_lines(points, "FOOD", "Ẩm thực Huế và Đà Nẵng?")
    assert status == "PARTIAL"
    assert "Bún bò" in " ".join(lines)
    assert "Đà Nẵng" in " ".join(lines)
    assert "Thành phố ven biển" not in " ".join(lines)
    assert _catalog_background_lines(points[1:], "FOOD", "Ẩm thực Đà Nẵng?") == ([], "UNKNOWN")
    assert _catalog_background_lines([{"name": "Huế", "catalog": {"food": "Chưa có dữ liệu"}}], "FOOD", "Ẩm thực Huế?") == ([], "UNKNOWN")


def test_partial_catalog_and_causal_gap_cannot_pass_contract_with_numeric_background():
    cases = [("FOOD", "Ẩm thực Huế và Đà Nẵng?", "Huế có 3 món ăn đặc trưng. Chưa có thông tin về Đà Nẵng.", "dữ kiện theo chủ đề cho các địa điểm còn thiếu"),
             ("HISTORY", "Vì sao Hội An phát triển?", "Lịch sử Hội An có mốc năm 1999.", "nguyên nhân trực tiếp")]
    for domain, question, answer, gap in cases:
        result = {"intent": domain, "answer": answer, "data_status": "PARTIAL", "answer_scope_gaps": [gap]}
        evaluation = evaluate_case(question, domain, result)
        assert not evaluation["ok"]
        assert "knowledge_gap_declared" in evaluation["failures"]


def test_multi_subject_coverage_uses_entity_id_before_name():
    from conversation_engine import _uncovered_subjects
    a = {"name": "Huế", "entity_id": "test:1"}
    b = {"name": "Đà Nẵng", "entity_id": "test:2"}
    assert _uncovered_subjects([a, b], [{"entity_id": "test:1", "destination": "Huế"}]) == [b]
    assert _uncovered_subjects([a, b], [{"entity_id": "test:3", "destination": "Huế"}]) == [a, b]
    assert _uncovered_subjects([a, b], [{"destination": "Huế"}, {"destination": "Đà Nẵng"}]) == []


def test_catalog_placeholder_is_not_a_specialist_fact():
    from conversation_engine import _knowledge_fact_for_domain
    assert _knowledge_fact_for_domain({"catalog": {"food": "Chưa có dữ liệu ẩm thực"}, "summary": "Ẩm thực"}, "FOOD") == ""
    assert _knowledge_fact_for_domain({"catalog": {"food": "Món ăn địa phương"}}, "FOOD") == "Món ăn địa phương"


def test_followups_prioritize_primary_and_do_not_reresolve_explicit_empty_places(monkeypatch):
    engine = ConversationIntelligenceEngine()
    monkeypatch.setattr(engine, "_primary_intent", lambda q, intents: "HISTORY")
    def fail(*args):
        raise AssertionError("Explicit empty resolution should not trigger a new lookup")
    monkeypatch.setattr(engine, "resolve_places", fail)
    result = engine.predict_questions("Lịch sử", ["FOOD", "HISTORY"], [])
    assert result[0] == "Có câu chuyện nào hay để kể cho khách?"


def test_admin_registry_answers_every_subject_and_tracks_missing():
    from conversation_engine import _registry_scope_answer
    from province_data import PROVINCE_CATALOG_CURRENT
    a = {"name": "Hội An", "admin_unit": "Thành phố Đà Nẵng",
         "admin_type": "thành phố", "admin_region": "Miền Trung"}
    b = {"name": "Huế", "admin_unit": "Thành phố Huế", "admin_type": "thành phố"}
    lines, status, sources, missing = _registry_scope_answer([a, b], "ADMIN")
    assert status == "VERIFIED"
    assert not missing
    assert "Hội An" in lines[0] and "Thành phố Huế" in lines[1]
    assert sources == ["Vietnam Province Catalog " + PROVINCE_CATALOG_CURRENT["version"]]
    lines, status, _, missing = _registry_scope_answer([a, {"name": "Điểm chưa rõ"}], "ADMIN")
    assert status == "PARTIAL" and missing == ["Điểm chưa rõ"]
    assert any("Điểm chưa rõ" in line for line in lines)
    assert _registry_scope_answer([{"name": "Điểm chưa rõ"}], "ADMIN")[1] == "UNKNOWN"


def test_geography_registry_keeps_poi_scope_separate():
    from conversation_engine import _registry_scope_answer
    a = {"name": "Thành phố Hà Nội", "entity_id": "adm:01", "entity_type": "PROVINCE",
         "catalog": {"highlights": ["POI A"]}}
    b = {"name": "Thành phố Huế", "entity_id": "adm:46", "entity_type": "PROVINCE",
         "catalog": {"highlights": ["POI B"]}}
    lines, status, _, missing = _registry_scope_answer([a, b], "GEOGRAPHY")
    assert status == "VERIFIED" and not missing
    assert any(a["name"] in line and "POI A" in line and "POI B" not in line for line in lines)
    assert any(b["name"] in line and "POI B" in line and "POI A" not in line for line in lines)


def test_legacy_claim_lineage_is_preserved_only_for_rendered_approved_fact():
    from conversation_engine import _legacy_evidence_identity
    item = {"source_type": "verified_knowledge", "status": "VERIFIED",
            "entity_id": "adm:48", "topic_id": "topic:26",
            "claim_ids": ["k:fixture"], "summary": "Dữ kiện ẩm thực đã duyệt."}
    urls = ["https://example.org/reviewed"]
    assert _legacy_evidence_identity(item, item["summary"], urls) == {
        "entity_id": "adm:48", "topic_id": "topic:26", "claim_ids": ["k:fixture"]}
    assert not _legacy_evidence_identity(item, "Nội dung khác", urls)
    assert not _legacy_evidence_identity(item, item["summary"], [])
    assert not _legacy_evidence_identity(dict(item, source_type="curated_catalog"), item["summary"], urls)
    assert not _legacy_evidence_identity(dict(item, catalog={"food": "Nội dung khác"}), item["summary"], urls)


def test_exact_verified_lookup_skips_unused_inline_research(monkeypatch):
    import conversation_engine as mod
    monkeypatch.setattr(mod, "_published_source_urls", lambda item: item.get("source_urls", []))
    item = {"source_type": "verified_knowledge", "status": "VERIFIED",
            "entity_id": "adm:48", "topic_id": "topic:26", "domain": "FOOD",
            "category": "ẩm thực", "claim_ids": ["k:fixture"],
            "summary": "Dữ kiện ẩm thực đã duyệt.", "source_urls": ["https://example.org/reviewed"]}
    places = [{"name": "Đà Nẵng", "entity_id": "adm:48"}]
    eligible = mod._can_skip_inline_reference_research
    assert eligible("Ẩm thực Đà Nẵng?", "FOOD", places, [item], "VERIFIED")
    assert not eligible("Nguồn gốc ẩm thực Đà Nẵng?", "FOOD", places, [item], "VERIFIED")
    assert not eligible("Ẩm thực Đà Nẵng?", "FOOD", places, [item], "REFERENCE")
    assert not eligible("Ẩm thực Đà Nẵng?", "FOOD", places, [dict(item, entity_id="adm:01")], "VERIFIED")
    assert not eligible("Ẩm thực Đà Nẵng và Huế?", "FOOD", places + [{"entity_id": "adm:46"}], [item], "VERIFIED")


def test_route_partial_provider_metrics_and_resolved_coordinates():
    from geo_temporal_intelligence import plan_stop, route_distance, route_duration_minutes
    a = {"name":"A","lat":16.05,"lon":108.2,"catalog":{"name":"A"}}
    b = {"name":"B","lat":15.88,"lon":108.33,"catalog":{"name":"B"}}
    result = plan_stop(a,b,route_result={"routes":[{"distance":30000}]})
    assert result["ok"] and result["distance_type"] == "LIVE_ROAD_ROUTE"
    assert result["duration_type"] == "PLANNING_ESTIMATE"
    for invalid in (float("inf"),float("nan"),True,"30000",-1):
        assert route_distance({"routes":[{"distance":invalid}]}) is None
        assert route_duration_minutes({"routes":[{"duration":invalid}]}) is None
    assert route_duration_minutes({"routes":[{"duration":12}]}) == 1


def test_route_answer_labels_missing_provider_duration(monkeypatch):
    engine = ConversationIntelligenceEngine()
    monkeypatch.setattr(OPEN_API_ADAPTER,"route",lambda *a,**kw:envelope([{"distance":30000}]))
    result = engine.answer("Khoảng cách và thời gian di chuyển từ Đà Nẵng đến Hội An là bao nhiêu?",allow_inline_research=False)
    assert result["data_status"] == "PARTIAL"
    assert "chỉ là ước tính lập kế hoạch" in result["answer"]


@pytest.mark.parametrize("failed_first", [False, True])
def test_weather_partial_provider_failure_preserves_other_place(monkeypatch, failed_first):
    from datetime import datetime, timedelta, timezone
    engine = ConversationIntelligenceEngine()
    today = datetime.now(timezone(timedelta(hours=7))).date()
    calls = []
    def weather(*args, **kwargs):
        calls.append(args)
        if len(calls) == (1 if failed_first else 2):
            raise RuntimeError("Synthetic provider failure")
        return {"ok":True,"freshness":{"state":"LIVE"},"data":{"daily":{
            "time":[(today+timedelta(days=i)).isoformat() for i in range(7)],
            "temperature_2m_min":[23]*7,"temperature_2m_max":[28]*7,
            "precipitation_probability_max":[40]*7,"wind_speed_10m_max":[15]*7,
            "weather_code":[3]*7}}}
    monkeypatch.setattr(OPEN_API_ADAPTER,"weather",weather)
    answer = engine.answer("Thời tiết hôm nay tại Đà Nẵng và Hội An thế nào?",allow_inline_research=False)
    assert len(calls)==2
    assert answer["data_status"]=="PARTIAL"
    assert "40%" in answer["answer"]
    assert "Chưa có dự báo đủ tin cậy cho:" in answer["answer"]
    assert any("dự báo còn thiếu:" in gap for gap in answer["answer_scope_gaps"])


def test_alternative_rejects_unrelated_or_reversed_geometry():
    a=road([108.3,15.98])
    reverse={**a,"geometry":{"type":"LineString","coordinates":list(reversed(a["geometry"]["coordinates"]))}}
    wrong={**a,"geometry":{"type":"LineString","coordinates":[[105.8,21.0],[106.0,21.1]]}}
    assert alternative_route_options(envelope([a,reverse,wrong]),endpoints=((16.05,108.2),(15.88,108.33))) == alternative_route_options(envelope([a]))


@pytest.mark.parametrize("kind,state",[
    ("disabled","PROVIDER_DISABLED"),("stale","FRESHNESS_UNCONFIRMED"),
    ("same_summary","NO_DISTINCT_DESCRIBED_ALTERNATIVE"),("valid","ROUTE_OPTIONS_AVAILABLE"),
])
def test_route_state_separates_provider_and_evidence(monkeypatch,kind,state):
    engine=ConversationIntelligenceEngine()
    points=[{"name":"Đà Nẵng","lat":16.05,"lon":108.2},{"name":"Hội An","lat":15.88,"lon":108.33}]
    monkeypatch.setattr(engine,"_coordinates_for_place",lambda p:(p["lat"],p["lon"]))
    payload=envelope([road([108.3,15.98]),road([108.31,15.96],"Đường khác" if kind!="same_summary" else "Đường thử nghiệm")])
    if kind=="disabled":
        payload={"ok":False,"disabled":True}
    if kind=="stale":
        payload["freshness"]={"state":"STALE"}
    monkeypatch.setattr(OPEN_API_ADAPTER,"route",lambda *a,**kw:payload)
    result=engine._alternative_route_answer(QUERY,["ROUTE"],points)
    assert result["route_diagnostics"]["state"]==state
    assert result["route_diagnostics"]["traffic_verified"] is False
    assert result["route_diagnostics"]["weather_safety_verified"] is False
    assert (result["data_status"]=="LIVE")== (kind=="valid")
    if kind!="valid":
        assert result["answer_scope_gaps"]


def test_invalid_route_coordinates_never_request_provider(monkeypatch):
    engine=ConversationIntelligenceEngine()
    points=[{"name":"A","lat":91,"lon":108},{"name":"B","lat":16,"lon":108}]
    monkeypatch.setattr(engine,"_coordinates_for_place",lambda p:(p["lat"],p["lon"]))
    def denied(*a,**kw): raise AssertionError("unexpected provider")
    monkeypatch.setattr(OPEN_API_ADAPTER,"route",denied)
    result=engine._alternative_route_answer(QUERY,["ROUTE"],points)
    assert result["route_diagnostics"]["state"]=="ENDPOINT_COORDINATES_UNAVAILABLE"
    assert result["data_status"]=="UNKNOWN"


def test_stop_candidates_require_actual_route_geometry():
    from geo_temporal_intelligence import plan_stop
    a = {"name": "A", "lat": 16, "lon": 108}
    b = {"name": "B", "lat": 16, "lon": 109}
    places = [{"name": "Near straight line", "lat": 16, "lon": 108.5}]
    r = plan_stop(a, b, route_result={"routes": [{"distance": 150000,
                  "duration": 9000}]}, places=places)
    assert r["corridor_candidates"] == []
    assert r["corridor_status"] == "GEOMETRY_UNAVAILABLE"


def test_stop_candidates_follow_curved_route_not_straight_line():
    from geo_temporal_intelligence import plan_stop
    a = {"name": "A", "lat": 16, "lon": 108}
    b = {"name": "B", "lat": 16, "lon": 109}
    places = [{"name": "On actual road", "lat": 16.4, "lon": 108.5},
              {"name": "Near straight line", "lat": 16, "lon": 108.5}]
    geom = {"type": "LineString", "coordinates": [[108, 16], [108, 16.4],
                                                  [109, 16.4], [109, 16]]}
    r = plan_stop(a, b, route_result={"routes": [{"distance": 200000,
                  "duration": 9000, "geometry": geom}]}, places=places)
    assert [x["name"] for x in r["corridor_candidates"]] == ["On actual road"]
    assert r["corridor_status"] == "ROUTE_GEOMETRY_CANDIDATES_ONLY"


def test_stop_does_not_use_reversed_route_geometry():
    from geo_temporal_intelligence import plan_stop
    a = {"name": "A", "lat": 16, "lon": 108}
    b = {"name": "B", "lat": 16, "lon": 109}
    geom = {"type": "LineString", "coordinates": [[109, 16], [108, 16]]}
    r = plan_stop(a, b, route_result={"routes": [{"distance": 110000,
                  "duration": 9000, "geometry": geom}]},
                  places=[{"name": "Mid", "lat": 16, "lon": 108.5}])
    assert r["corridor_candidates"] == []
    assert r["corridor_status"] == "GEOMETRY_UNAVAILABLE"
    assert r["distance_type"] == "GEOGRAPHIC_ESTIMATE"
    assert r["duration_type"] == "PLANNING_ESTIMATE"


def test_stop_rejects_corrupt_supplied_route_instead_of_using_its_metrics():
    from geo_temporal_intelligence import plan_stop
    a = {"name": "A", "lat": 16, "lon": 108}
    b = {"name": "B", "lat": 16, "lon": 109}
    for geometry in (
        {"type": "LineString", "coordinates": [[108, 16], [108.5, float("nan")], [109, 16]]},
        {"type": "LineString", "coordinates": [[108, 16], [-179, 16], [109, 16]]},
        {"type": "Point", "coordinates": [108, 16]},
        "not a GeoJSON line",
    ):
        result = plan_stop(a, b, route_result={"routes": [
            {"distance": 110000, "duration": 9000, "geometry": geometry}]})
        assert result["distance_type"] == "GEOGRAPHIC_ESTIMATE"
        assert result["duration_type"] == "PLANNING_ESTIMATE"
        assert result["route_reference_candidates"] == []
