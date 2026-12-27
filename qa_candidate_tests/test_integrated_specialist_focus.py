"""Integrated candidate: one focus contract from intent to actual specialist output.
Mock providers; no production, publication or changes to the sealed 300-case gate.
"""
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from answer_focus import operational_focus, question_focus, service_focus_guidance
from cognitive_control import plan, review
from conversation_engine import ConversationIntelligenceEngine, _registry_scope_answer
from language_core import compose_overview
from selfqa_feedback_loop import offline
from weather_tour_analysis import daily_rows, focused_forecast_details


def test_geography_preserves_scope_without_merging_location_and_poi():
    p = {"name":"Điểm mẫu","admin_unit":"Tỉnh mẫu","admin_type":"tỉnh",
         "region":"Miền Trung","catalog":{"highlights":["Địa danh mẫu"]}}
    location = operational_focus("Điểm mẫu nằm chính xác ở đâu?", "GEOGRAPHY")
    nearby = operational_focus("Các địa danh lân cận Điểm mẫu?", "GEOGRAPHY")
    a = _registry_scope_answer([p],"GEOGRAPHY",focuses=location)
    b = _registry_scope_answer([p],"GEOGRAPHY",focuses=nearby)
    assert "Địa danh mẫu" not in " ".join(a[0])
    assert "Địa danh mẫu" in " ".join(b[0])
    assert "khoảng cách thực tế" in " ".join(b[0])
    assert a[1] == b[1]
    assert set(operational_focus("Nằm chính xác ở đâu, có gì lân cận?", "GEOGRAPHY")) == {"LOCATION","NEARBY_POI"}


def test_forecast_and_hazards_reuse_validated_dates():
    rows = daily_rows({"time":["2026-12-12","2026-12-13"],
        "precipitation_probability_max":[5,85], "wind_speed_10m_max":[5,40],
        "temperature_2m_min":[20,22],"temperature_2m_max":[30,32],
        "weather_code":[1,95]}, "2026-12-12", selected_date="2026-12-13")
    forecast = focused_forecast_details(rows, ["FORECAST"])
    hazard = focused_forecast_details(rows, ["HAZARDS"])
    assert len(forecast)==1 and "13/12" in forecast[0] and "85%" in forecast[0]
    assert "12/12" not in " ".join(forecast)
    assert "không phải xác nhận an toàn" in " ".join(hazard)
    assert forecast!=hazard
    assert "Cần bổ sung chỉ số" in " ".join(focused_forecast_details(
        [{"date":"2026-12-13","rain":5}],["HAZARDS"]))


def test_actual_weather_answer_uses_shared_focus_contract():
    today=datetime.now(timezone(timedelta(hours=7))).date()
    payload={"ok":True,"freshness":{"state":"CACHE"},"data":{"daily":{
        "time":[today.isoformat(),(today+timedelta(days=1)).isoformat()],
        "temperature_2m_min":[20,22],"temperature_2m_max":[30,32],
        "precipitation_probability_max":[10,85],"wind_speed_10m_max":[5,40],
        "weather_code":[1,95]}}}
    engine=ConversationIntelligenceEngine()
    q1="Dự báo thời tiết Đà Nẵng"
    q2="Rủi ro mưa, bão, gió, nắng nóng hoặc điều kiện bất lợi nào cần lưu ý tại Đà Nẵng?"
    with offline(), patch.object(engine,"_coordinates_for_place",return_value=(16.05,108.2)), patch("conversation_engine.OPEN_API_ADAPTER.weather",return_value=payload):
        first=engine.answer(q1,allow_inline_research=False)
        second=engine.answer(q2,allow_inline_research=False)
    assert first["intent"]==second["intent"]=="WEATHER"
    assert first["query_contract"]["requested_focuses"]==["FORECAST"]
    assert second["query_contract"]["requested_focuses"]==["HAZARDS"]
    assert first["answer"]!=second["answer"]
    assert "dữ liệu lưu tạm" in first["answer"] and "dữ liệu lưu tạm" in second["answer"]
    assert "không phải xác nhận an toàn" in second["answer"]


def test_service_focus_is_checklist_not_local_claim():
    a=service_focus_guidance("Những dịch vụ thiết yếu quanh điểm đến là gì?")
    b=service_focus_guidance("Có nhà hàng, lưu trú, mua sắm nào?")
    assert "không phải danh sách cơ sở đang hoạt động" in " ".join(a)
    assert "khả năng phục vụ đoàn" in " ".join(b)
    assert a!=b
    assert not service_focus_guidance("Dịch vụ du lịch?")


def test_review_detects_specialist_focus_mismatch_without_claiming_truth():
    q="Dự báo thời tiết Đà Nẵng"
    baseline=plan(q,"WEATHER",[],[{"name":"Đà Nẵng"}])
    result={"answer":"Dự báo", "places":[{"name":"Đà Nẵng"}],
            "data_status":"LIVE","weather":{"Đà Nẵng":[{"rain":0}]},
            "query_contract":{"requested_focuses":["HAZARDS"]}}
    audit=review(baseline,result)
    assert audit["focus_mismatch"] and audit["explicit_gap"]
    assert audit["status"]=="NEEDS_REVIEW" and not audit["verified_truth"]


def test_display_deduplicates_without_mutating_selected_facets():
    from copy import deepcopy
    common={"entity_id":"qa:one","subject":"Điểm mẫu","label":"Mẫu",
            "facts":[{"slot":"sample","value":"Dữ kiện mẫu","event_year":None}]}
    sections=[{**deepcopy(common),"facet":"topic:18"},{**deepcopy(common),"facet":"topic:25"}]
    before=deepcopy(sections)
    assert "\n".join(compose_overview(sections)).count("Dữ kiện mẫu")==1
    assert sections==before


def test_actual_geography_location_not_overwritten_by_related_pois():
    engine=ConversationIntelligenceEngine()
    with offline():
        first=engine.answer("Quảng Ngãi nằm chính xác ở đâu và thuộc đơn vị hành chính nào?",allow_inline_research=False)
        second=engine.answer("Các địa danh/POI quan trọng lân cận Quảng Ngãi là gì?",allow_inline_research=False)
    assert first["query_contract"]["requested_focuses"]==["LOCATION"]
    assert second["query_contract"]["requested_focuses"]==["NEARBY_POI"]
    assert "Tỉnh Quảng Ngãi" in first["answer"]
    assert "chùa Thiên Ấn" not in first["answer"]
    from pathlib import Path
    if (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip() == "1.0.0":
        # Clean foundation deliberately excludes historical POI payloads.
        # Actual answer must preserve the gap rather than import/invent one.
        assert "Thiên Ấn" not in second["answer"]
        assert "chưa có danh sách POI lân cận đã xác minh" in second["answer"]
    else:
        assert "Thiên Ấn" in second["answer"]
    assert first["answer"]!=second["answer"]


def test_empty_media_inventory_preserves_unknown_and_audit_scope():
    engine=ConversationIntelligenceEngine()
    audit={"total":0,"blocked":0,"publishable":0,"issue_counts":{},
           "scope":"EXACT_STORED_LABEL_ONLY","inventory_sha256":"a"*64,
           "records":[],"pixel_checks_performed":0,"external_calls":0}
    rec={"entities":[{"name":"Hội An","entity_id":"dst:hoi-an","is_geographic":True}]}
    with patch("knowledge_recognition.recognize",return_value=rec),patch("media_warehouse.audit_inventory",return_value=audit):
        result=engine._media_inventory_answer("Kiểm tra kho ảnh Hội An có ảnh gắn sai không?","MEDIA",["MEDIA"],[{"name":"Hội An","entity_id":"dst:hoi-an"}])
    assert result["data_status"]=="UNKNOWN" and not result["knowledge_evidence"]
    assert result["answer_scope_gaps"]
    assert result["media_inventory_audit"]["pixel_checks_performed"]==0
    assert "Không thể kết luận" in result["answer"]


def test_geography_metadata_alone_does_not_verify_poi_coverage():
    p = {"name": "Thành phố Huế", "entity_id": "adm:46", "entity_type": "PROVINCE",
         "region": "Miền Trung", "catalog": {"name": "Thành phố Huế"}}
    with offline():
        location = _registry_scope_answer([p], "GEOGRAPHY", focuses=["LOCATION"])
        nearby = _registry_scope_answer([p], "GEOGRAPHY", focuses=["NEARBY_POI"])
    assert location[1] == "VERIFIED"
    assert nearby[1] == "UNKNOWN"
    assert nearby[3] == [p["name"]]
    assert "chưa có danh sách POI" in " ".join(nearby[0])
