import json

import pytest

from conversation_engine import ConversationIntelligenceEngine


def test_vietnam_wide_place_resolution():
    e=ConversationIntelligenceEngine()
    for q, expected in [("Ninh Bình", "Ninh Bình"), ("Cao Bằng", "Cao Bằng"), ("Phú Quốc", "Phú Quốc"), ("Cà Mau", "Cà Mau")]:
        places=e.resolve_places(q)
        assert places and expected in places[0]["name"]


def test_multi_intent_understanding():
    e=ConversationIntelligenceEngine()
    intents=e.detect_intents("Khách Ấn Độ đi Huế, nếu mưa thì nên thuyết minh và đổi lịch thế nào?")
    assert "WEATHER" in intents
    assert "TOURIST_PROFILE" in intents
    assert "GUIDE_SCRIPT" in intents or "PLAN_B" in intents


def test_predicts_followup_questions():
    e=ConversationIntelligenceEngine()
    q=e.predict_questions("Lăng Khải Định")
    assert len(q)>=3
    assert any("thuyết minh" in x.lower() for x in q)


def test_unknown_does_not_invent_facts():
    e=ConversationIntelligenceEngine()
    r=e.answer("Một địa điểm không có trong kho dữ liệu HDVIA")
    assert r["confidence"] == "LOW"
    assert r["data_status"] == "UNKNOWN"
    assert not r["places"]
    answer = r["answer"].casefold()
    assert ("chưa có đủ dữ liệu" in answer or "chưa có nguồn dữ liệu" in answer)
    assert "tin cậy" in answer
    assert "thêm tên địa điểm" in answer
def test_high_frequency_landmark_aliases_resolve():
    e = ConversationIntelligenceEngine()
    assert [x["name"] for x in e.resolve_places("Bà Nà lịch sử")] == ["Bà Nà Hills"]
    assert [x["name"] for x in e.resolve_places("Ba Na văn hóa")] == ["Bà Nà Hills"]
    assert e.resolve_places("Linh Ứng văn hóa") == []
    assert [x["name"] for x in e.resolve_places("Chùa Linh Ứng Sơn Trà")] == ["Chùa Linh Ứng Sơn Trà"]


def test_action_intent_priority_for_rain_plan_b():
    e=ConversationIntelligenceEngine()
    r=e.answer("Nếu trời mưa ở Huế thì Plan B là gì?")
    assert r["intent"] == "PLAN_B"
    assert "WEATHER" in r["intents"]


def test_route_phrase_must_cover_mat_bao_lau():
    e=ConversationIntelligenceEngine()
    r=e.answer("Từ Đà Nẵng đi Hội An mất bao lâu?")
    assert r["intent"] == "ROUTE"
    assert "ROUTE" in r["intents"]


def test_explicit_subject_beats_incidental_weather_context():
    e=ConversationIntelligenceEngine()
    assert e.answer("Lịch sử Tháp Bà Ponagar có gì đáng kể? trong mùa mưa")["intent"] == "HISTORY"


def test_explicit_subject_beats_incidental_tourist_context():
    e=ConversationIntelligenceEngine()
    assert e.answer("Cố đô Huế có gì nổi bật? cho khách quốc tế")["intent"] == "DESTINATION"


def test_source_question_gets_knowledge_gap_priority():
    e=ConversationIntelligenceEngine()
    assert e.answer("Nguồn chính thức về Phong Nha – Kẻ Bàng là gì?")["intent"] == "KNOWLEDGE_GAP"


def test_route_without_journey_is_explicit_estimate_not_live(monkeypatch):
    monkeypatch.setattr("conversation_engine.OPEN_API_ADAPTER.route", lambda *_: {"ok":False,"freshness":{"state":"ERROR"}})
    e=ConversationIntelligenceEngine()
    r=e.answer("Từ Đà Nẵng đi Hội An mất bao lâu?")
    assert r["intent"] == "ROUTE"
    assert r["data_status"] == "ESTIMATE"
    answer=r["answer"].lower()
    assert "không phải khoảng cách đường bộ" in answer
    assert "chưa có dữ liệu định tuyến để xác định thời gian" in answer
    assert "hành lang tuyến" not in answer
    assert "bà nà hills" not in answer


def test_plan_b_without_live_context_does_not_invent_alternative():
    e=ConversationIntelligenceEngine()
    r=e.answer("Nếu trời mưa ở Huế thì Plan B là gì?")
    assert r["intent"] == "PLAN_B"
    assert r["data_status"] == "UNKNOWN"
    answer = r["answer"].casefold()
    assert "huế" in answer
    assert "chưa có đủ dữ liệu" in answer
    assert "thời tiết" in answer and "lịch trình" in answer
    assert "để chốt một điểm thay thế cụ thể" in answer
    assert "phương án an toàn" in answer
    assert not r.get("knowledge_evidence")


def test_tourist_profile_does_not_stereotype_without_verified_profile():
    e=ConversationIntelligenceEngine()
    r=e.answer("Khách Ấn Độ đến Hội An nên lưu ý gì?")
    assert r["intent"] == "TOURIST_PROFILE"
    assert r["data_status"] == "UNKNOWN"
    answer = r["answer"].casefold()
    assert "hội an" in answer
    assert "chưa có đủ thông tin về đoàn" in answer
    assert any(marker in answer for marker in ("không nên suy đoán", "không suy diễn", "không nên suy diễn"))
    assert "quốc tịch" in answer
    assert "đặc điểm thực tế của đoàn" in answer
    assert not r.get("knowledge_evidence")

def test_route_intent_wins_when_weather_is_only_a_secondary_condition():
    e = ConversationIntelligenceEngine()
    queries = [
        "Nếu tuyến từ Đà Nẵng đến Hội An bị ùn tắc hoặc thời tiết xấu, lộ trình hoặc tuyến thay thế nào phù hợp?",
        "Nếu tuyến từ Hội An đến Huế bị ùn tắc hoặc thời tiết xấu, lộ trình hoặc tuyến thay thế nào phù hợp?",
        "Nếu tuyến từ Hà Nội đến Hạ Long bị ùn tắc hoặc thời tiết xấu, lộ trình hoặc tuyến thay thế nào phù hợp?",
    ]
    for query in queries:
        intents = e.detect_intents(query)
        assert "WEATHER" in intents  # Weather remains a supporting signal.
        assert e._primary_intent(query, intents) == "ROUTE"


def test_question_brain_does_not_generate_self_route_for_unmapped_entity(monkeypatch):
    from question_brain import QuestionBrain
    from knowledge_depth_engine import KnowledgeDepthEngine

    monkeypatch.setattr(KnowledgeDepthEngine, "questions", lambda *args, **kwargs: [])
    rows = QuestionBrain().generate(
        {"entity_id": "unknown-place", "name": "Làng cổ XYZ"},
        domains=["ROUTE"],
    )
    assert rows == []


def test_question_brain_route_template_uses_distinct_configured_target(monkeypatch):
    from question_brain import QuestionBrain
    from knowledge_depth_engine import KnowledgeDepthEngine

    monkeypatch.setattr(KnowledgeDepthEngine, "questions", lambda *args, **kwargs: [])
    rows = QuestionBrain().generate(
        {"entity_id": "da-nang", "name": "Đà Nẵng"},
        domains=["ROUTE"],
    )
    assert len(rows) == 2
    assert all("Đà Nẵng" in row["question"] for row in rows)
    assert all("Hội An" in row["question"] for row in rows)
    assert all("đến Đà Nẵng" not in row["question"] for row in rows)


@pytest.fixture
def curated_local_claims(monkeypatch):
    import knowledge_layer as knowledge
    from selfqa_feedback_loop import offline

    def reviewed(identifier, place, domain, subject, text):
        url = f"https://example.invalid/qa-curation/{identifier}"
        return {"id": identifier, "destination": place, "domain": domain, "status": "VERIFIED",
                "title": subject, "summary": text, "source": "Synthetic QA source",
                "source_type": "curated_official_reference", "publication_authorized": True,
                "verification_scope": "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY",
                "source_urls": [url], "provenance": [{"url": url, "source": "QA", "locator": "1"}]}

    festival = reviewed("dn-festival-quanam", "Đà Nẵng", "FESTIVAL", "Quán Thế Âm",
                        "Quán Thế Âm là ví dụ lễ hội trong hồ sơ kiểm thử ở Đà Nẵng.")
    religion = reviewed("halong-religion-longtien", "Hạ Long", "RELIGION", "Long Tiên",
                        "Long Tiên là ví dụ tín ngưỡng trong hồ sơ kiểm thử ở Hạ Long.")
    pending = {**festival, "id": "qa-unreviewed-festival", "status": "CANDIDATE", "publication_authorized": False}
    fixture = [festival, religion, pending]
    entries = fixture
    caches = (knowledge.load_knowledge, knowledge._knowledge_index,
              knowledge._exact_place_claims, knowledge._search_knowledge_cached)

    def replace(rows):
        nonlocal entries
        entries = list(rows)
        for cache in caches:
            cache.cache_clear()

    replace(fixture)
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setattr(knowledge, "load_knowledge", lambda: {"entries": entries})
    try:
        with offline():
            yield fixture, replace
    finally:
        replace(())


def test_exact_place_retrieval_excludes_other_entities_and_pending(curated_local_claims):
    from knowledge_layer import exact_place_claims
    rows, replace = curated_local_claims
    replace(())
    assert not {row["id"] for row in rows} & {hit["id"] for hit in exact_place_claims(["Đà Nẵng"])}
    for order in (rows, list(reversed(rows))):
        replace(order)
        hits = exact_place_claims(["Đà Nẵng"])
        assert any(row["id"] == "dn-festival-quanam" for row in hits)
        assert all(row.get("destination") == "Đà Nẵng" for row in hits)
        assert all(row.get("status", "VERIFIED") == "VERIFIED" for row in hits)
        assert not {rows[1]["id"], rows[2]["id"]} & {hit["id"] for hit in hits}


def test_stable_festival_answer_preserves_subject_and_does_not_claim_upcoming(curated_local_claims):
    from conversation_engine import ConversationIntelligenceEngine
    engine = ConversationIntelligenceEngine()
    result = engine.answer("Lễ hội hoặc sự kiện văn hóa nào gắn với Đà Nẵng?", allow_inline_research=False)
    assert result["intent"] == "FESTIVAL"
    assert "Đà Nẵng" in result["answer"]
    assert "Quán Thế Âm" in result["answer"]
    evidence, = [row for row in result["knowledge_evidence"] if row.get("claim_key") == "FESTIVAL"]
    assert evidence["source_urls"] == curated_local_claims[0][0]["source_urls"]
    upcoming = engine.answer("Tại Đà Nẵng, thời gian, địa điểm và hoạt động của các sự kiện sắp tới là gì?",
                             allow_inline_research=False)
    assert upcoming["intent"] == "CURRENT_EVENTS"
    assert upcoming["data_status"] != "VERIFIED"
    assert "chưa có đủ dữ liệu" in upcoming["answer"].lower()


def test_event_conflict_reaches_real_conversation_without_confirming_dates(monkeypatch):
    from datetime import date
    import reviewed_event_notices as notices
    from tests.event_leads_fixture import synthetic_event_leads
    original=notices.upcoming_reference_leads
    monkeypatch.setattr(notices,"_read",lambda: {})
    monkeypatch.setattr(notices,"upcoming_reference_leads",
                        lambda q,p: original(q,p,today=date(2026,12,13)))
    with synthetic_event_leads() as (path, snapshot):
        engine=ConversationIntelligenceEngine()
        question = "Tại Huế, thời gian, địa điểm và hoạt động của các sự kiện sắp tới là gì?"
        assert "11/12/2026 – 25/12/2026" not in engine.answer(question, allow_inline_research=False)["answer"]
        path.write_text(json.dumps({**snapshot, "records": []}), encoding="utf-8")
        empty = engine.answer(question, allow_inline_research=False)
        assert empty["data_status"] == "UNKNOWN" and not empty["knowledge_evidence"]
        assert "11/12/2026 – 25/12/2026" not in empty["answer"]

        row, = [record for record in snapshot["records"] if record["entity_id"] == "dst:hue"]
        row.update(start="2026-12-15", end="2026-12-22")
        first, second = row["schedule_conflict"]["source_records"]
        first.update(start="2026-12-11", end="2026-12-25")
        second.update(start=row["start"], end=row["end"])
        path.write_text(json.dumps(snapshot), encoding="utf-8")
        hue=engine.answer(question, allow_inline_research=False)
        dn=engine.answer("Tại Đà Nẵng, thời gian, địa điểm và hoạt động của các sự kiện sắp tới là gì?",
                         allow_inline_research=False)
    assert hue["intent"]=="CURRENT_EVENTS"
    assert hue["data_status"]=="UNKNOWN"
    assert "11/12/2026 – 25/12/2026" in hue["answer"]
    assert "15/12/2026 – 22/12/2026" in hue["answer"]
    assert "Chưa xác nhận lịch nào còn hiệu lực" in hue["answer"]
    assert not hue.get("knowledge_evidence")
    assert "11/12/2026 – 25/12/2026" not in dn["answer"]


def test_curated_explicit_topic_does_not_leak_into_other_domains(curated_local_claims):
    from conversation_engine import _knowledge_fact_for_domain
    from knowledge_layer import exact_place_claims
    row = next(r for r in exact_place_claims(["Hạ Long"]) if r["id"] == "halong-religion-longtien")
    assert row["source_urls"] == curated_local_claims[0][1]["source_urls"]
    assert "Long Tiên" in _knowledge_fact_for_domain(row, "RELIGION")
    assert _knowledge_fact_for_domain(row, "SERVICE") == ""
    assert _knowledge_fact_for_domain(row, "CURRENT_STATUS") == ""
    assert _knowledge_fact_for_domain(row, "FESTIVAL") == ""


def test_explicit_itinerary_keeps_primary_intent_with_weather_and_route():
    e = ConversationIntelligenceEngine()
    query = "Lập hành trình 3 ngày Huế – Đà Nẵng – Hội An, kiểm tra thời tiết và khoảng cách"
    assert e._primary_intent(query, e.detect_intents(query)) == "ITINERARY"


def test_combined_service_request_does_not_collapse_to_accommodation():
    e = ConversationIntelligenceEngine()
    query = "Gần Hội An, có nhà hàng, lưu trú, mua sắm hoặc dịch vụ hỗ trợ đáng tin cậy nào?"
    assert e._primary_intent(query, e.detect_intents(query)) == "SERVICE"


def test_intent_detection_resolves_places_only_once(monkeypatch):
    e = ConversationIntelligenceEngine()
    calls = []
    def resolve(query):
        calls.append(query)
        return [{"name": "Huế"}]
    monkeypatch.setattr(e, "_local_geographic_places", resolve)
    assert e.detect_intents("Lịch sử Huế")
    assert len(calls) == 1


def test_interactive_stable_answer_skips_inline_research(monkeypatch):
    import conversation_engine as module
    def unexpected(*args, **kwargs):
        raise AssertionError("stable answer must not start inline acquisition")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "1")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH", "1")
    calls = []
    def record(*args, **kwargs):
        calls.append(True)
        return unexpected()
    monkeypatch.setattr(module.KnowledgeSelfHealingEngine, "ensure", record)
    e = ConversationIntelligenceEngine()
    e.set_external_enricher(record)
    answer = e.answer("Lịch sử Cố đô Huế", allow_inline_research=False)
    assert answer["intent"] == "HISTORY"
    assert answer["answer"]
    assert not calls


def test_interactive_stable_path_preserves_operational_boundary(monkeypatch):
    import app as hd
    calls = []
    def no_journey(*args, **kwargs):
        calls.append("journey")
        return None, "test"
    monkeypatch.setattr(hd, "_safe_journey_analyze", no_journey)
    monkeypatch.setattr(hd, "_destination_context_for_places", lambda places, **kwargs: [])
    monkeypatch.setattr(hd, "_queue_knowledge_update", lambda result: None)
    with hd.app.test_request_context("/"):
        result, error = hd._ai_query_analyze("Lịch sử Cố đô Huế")
        assert not error and result["intent"] == "HISTORY" and not result["days"]
        assert not calls
        hd._ai_query_analyze("Lập hành trình 3 ngày Huế – Đà Nẵng – Hội An, kiểm tra thời tiết")
        assert calls == ["journey"]



def test_place_resolution_scope_isolated_and_reuses_empty_results(monkeypatch):
    import pytest
    from conversation_engine import reuse_place_resolution
    e = ConversationIntelligenceEngine()
    other = ConversationIntelligenceEngine()
    calls = []
    def resolve(query):
        calls.append(query)
        return [{'name': query}] if query else []
    monkeypatch.setattr(e, '_resolve_places_uncached', resolve)
    monkeypatch.setattr(other, '_resolve_places_uncached', resolve)
    @reuse_place_resolution
    def nested():
        return e.resolve_places('Huế')
    @reuse_place_resolution
    def request_scope():
        first = e.resolve_places('Huế')
        first[0]['name'] = 'changed'
        assert nested() == [{'name': 'Huế'}]
        assert e.resolve_places('') == e.resolve_places('') == []
        assert e.resolve_places('Hội An') == [{'name': 'Hội An'}]
        assert other.resolve_places('Huế') == [{'name': 'Huế'}]
    request_scope()
    assert calls == ['Huế', '', 'Hội An', 'Huế']
    request_scope()
    assert calls == ['Huế', '', 'Hội An', 'Huế'] * 2
    @reuse_place_resolution
    def failing_scope():
        e.resolve_places('Huế')
        raise RuntimeError('test cleanup')
    with pytest.raises(RuntimeError):
        failing_scope()
    assert e.resolve_places('Huế') == [{'name': 'Huế'}]
    assert len(calls) == 10


def test_interactive_answer_reuses_identical_place_resolution(monkeypatch):
    import app as hd
    engine = hd.conversation_engine
    original = engine._resolve_places_uncached
    calls = []
    def resolve(query):
        calls.append(query)
        return original(query)
    monkeypatch.setenv('HDVIA_AUTO_ENTITY_RESOLVE', '0')
    monkeypatch.setenv('HDVIA_BETA3_COGNITION_PREVIEW', '0')
    monkeypatch.setattr(engine, '_resolve_places_uncached', resolve)
    monkeypatch.setattr(hd, '_destination_context_for_places', lambda *args, **kwargs: [])
    monkeypatch.setattr(hd, '_queue_knowledge_update', lambda *args, **kwargs: None)
    query = 'Lịch sử Huế'
    with hd.app.test_request_context('/'):
        result, error = hd._ai_query_analyze(query)
        assert not error and result['intent'] == 'HISTORY' and result['answer']
        assert calls.count(query) == 1
        result, error = hd._ai_query_analyze(query)
        assert not error and result['intent'] == 'HISTORY'
        assert calls.count(query) == 2


def test_equal_rounded_route_times_do_not_invent_fastest(monkeypatch):
    import conversation_engine as mod
    from selfqa_feedback_loop import offline
    e=mod.ConversationIntelligenceEngine()
    places=[{"name":"Đà Nẵng","entity_id":"dst:da-nang","lat":16.05,"lon":108.2},
            {"name":"Hội An","entity_id":"dst:hoi-an","lat":15.88,"lon":108.33}]
    monkeypatch.setattr(mod.OPEN_API_ADAPTER,"route",lambda *a,**kw:
                        {"ok":True,"freshness":{"state":"LIVE"}})
    monkeypatch.setattr(mod,"alternative_route_options",lambda *a,**kw:[
        {"distance_km":30.0,"duration_minutes":40,"road_summary":"Tuyến A"},
        {"distance_km":31.0,"duration_minutes":40,"road_summary":"Tuyến B"}])
    q="Nếu tuyến từ Đà Nẵng đến Hội An bị ùn tắc, tuyến thay thế nào phù hợp?"
    with offline():
        r=e._alternative_route_answer(q,["ROUTE"],places)
    assert "cùng thời gian" in r["answer"]
    assert "Tuyến A" in r["answer"] and "Tuyến B" in r["answer"]
    assert "ngắn nhất" not in r["answer"]
    assert not r["route_diagnostics"]["traffic_verified"]


def test_conversation_coordinate_lookup_shares_adapter_cache_and_respects_expiry(monkeypatch):
    import api_adapters
    import conversation_engine as mod
    adapter=api_adapters.OpenAPIAdapter()
    adapter.live_geocoding=True
    adapter.cache_ttls["geocode"]=10
    clock=[1000.0]
    monkeypatch.setattr(api_adapters.time,"time",lambda:clock[0])
    calls=[]
    def provider(name,count,language):
        calls.append(name)
        return {"ok":True,"data":{"results":[{"name":name,"country_code":"VN",
                "latitude":16.0,"longitude":108.0+len(calls)/100}]}}
    monkeypatch.setattr(api_adapters,"open_meteo_geocode",provider)
    monkeypatch.setattr(mod,"OPEN_API_ADAPTER",adapter)
    place={"name":"Điểm mẫu","entity_id":"qa:point"}
    a,b=mod.ConversationIntelligenceEngine(),mod.ConversationIntelligenceEngine()
    assert a._coordinates_for_place(place)==(16.0,108.01)
    assert b._coordinates_for_place(place)==(16.0,108.01)
    assert adapter.geocode_exact("Điểm mẫu",entity_id="qa:point")["cache"]=="hit"
    assert len(calls)==1
    clock[0]+=11
    assert a._coordinates_for_place(place)==(16.0,108.02)
    assert len(calls)==2
    adapter.live_geocoding=False
    assert a._coordinates_for_place(place)==(None,None)
    assert a._coordinates_for_place({**place,"lat":16.0,"lon":108.0})==(16.0,108.0)
    assert len(calls)==2


def test_conversation_coordinate_lookup_rejects_ambiguous_cached_provider_result(monkeypatch):
    import conversation_engine as mod
    rows=[{"name":"Điểm mẫu","country_code":"VN","latitude":16,"longitude":108},
          {"name":"Điểm mẫu","country_code":"VN","latitude":20,"longitude":105}]
    monkeypatch.setattr(mod.OPEN_API_ADAPTER,"geocode_exact",lambda name,**kw:
        {"ok":True,"cache":"hit","data":{"results":rows}})
    assert mod.ConversationIntelligenceEngine()._coordinates_for_place({"name":"Điểm mẫu"})==(None,None)


def test_reviewed_answer_cleaning_preserves_content_with_internal_like_words():
    from conversation_engine import _clean_user_answer
    fact="Nhà trưng bày giới thiệu kho dữ liệu về lịch sử địa phương."
    process="Danh mục này dùng làm nguồn discovery cho hệ thống."
    assert _clean_user_answer([fact,process],protected_lines={fact})==[fact]


def test_geographic_recognition_does_not_silently_drop_ninth_subject(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine
    e=ConversationIntelligenceEngine()
    entities=[{"entity_id":f"qa:{i}","name":f"Điểm {i}","is_geographic":True} for i in range(12)]
    monkeypatch.setattr(e,"recognition",lambda q:{"entities":entities,
        "ambiguities":[],"unresolved_specific":[]})
    assert e._resolve_places_uncached("Các điểm mẫu")==entities


def test_long_question_still_reaches_typed_plan(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine
    import knowledge_cognition
    e=ConversationIntelligenceEngine()
    rec={"entities":[],"ambiguities":[],"unresolved_specific":[]}
    monkeypatch.setattr(e,"recognition",lambda q:rec)
    seen=[]
    def plan(q,recognition,primary):
        seen.append(q)
        return None
    monkeypatch.setattr(knowledge_cognition,"plan_query",plan)
    question="Giới thiệu lịch sử. "+("Chi tiết "*350)
    assert len(question)>2500
    assert e._published_cognition_answer(question,"HISTORY",["HISTORY"],[]) is None
    assert seen==[question]


def test_intent_routing_does_not_send_queries_to_external_place_providers(monkeypatch):
    engine = ConversationIntelligenceEngine()
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "1")

    def unexpected_resolution(*args, **kwargs):
        raise AssertionError("Intent routing can only use local geographic evidence")

    monkeypatch.setattr(engine, "resolve_places", unexpected_resolution)
    assert engine.detect_intents("Thời tiết Đà Nẵng hôm nay")[0] == "WEATHER"
    assert "ITINERARY" in engine.detect_intents("Đà Nẵng – Hội An – Huế 3 ngày")
    assert "FOOD" in engine.detect_intents("Ẩm thực Hội An")
