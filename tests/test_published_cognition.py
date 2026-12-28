import pytest
import json
from pathlib import Path
from conversation_engine import ConversationIntelligenceEngine
from knowledge_layer import load_typed_claims
from knowledge_recognition import recognize
from knowledge_cognition import plan_query, synthesize

ROOT=Path(__file__).resolve().parents[1]

def production(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV","production")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW","0")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED","1")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION","1")

def test_exact_published_claims_are_available(monkeypatch):
    production(monkeypatch)
    rows=json.loads((ROOT/"data/warehouse/typed_knowledge_seed_v3.json").read_text())["records"]
    assert len(rows)==132
    assert len({r["knowledge_id"] for r in rows}) == 132
    assert {"typed-v3:dst:hoi-an:topic:27", "typed-v3:dst:da-nang:topic:27", "typed-v3:adm:79:topic:27"} <= {r["knowledge_id"] for r in rows}
    assert {"typed-v3:dst:ha-noi:topic:27", "typed-v3:dst:hue:topic:27"} <= {r["knowledge_id"] for r in rows}
    assert set(["typed-v3:dst:hue:topic:26/origin","typed-v3:dst:hue:topic:26/serving","typed-v3:dst:ha-noi:topic:26/origin","typed-v3:dst:ha-noi:topic:26/serving","typed-v3:dst:ha-long:topic:26/origin","typed-v3:dst:ha-long:topic:26/serving","typed-v3:dst:da-lat:topic:26/origin","typed-v3:dst:da-lat:topic:26/serving","typed-v3:adm:79:topic:26/origin","typed-v3:adm:79:topic:26/serving","typed-v3:rec:447e8be38c9a259a1644:topic:26/origin","typed-v3:rec:447e8be38c9a259a1644:topic:26/serving"]) <= {r["knowledge_id"] for r in rows}
    assert set(["typed-v3:dst:da-nang:topic:26/origin","typed-v3:dst:da-nang:topic:26/serving","typed-v3:dst:hoi-an:topic:26/origin","typed-v3:dst:hoi-an:topic:26/serving"]) <= {r["knowledge_id"] for r in rows}
    assert set(["typed-v3:dst:hoi-an:topic:09","typed-v3:dst:hue:topic:09","typed-v3:dst:ha-noi:topic:09","typed-v3:dst:ha-long:topic:09","typed-v3:adm:79:topic:09","typed-v3:rec:447e8be38c9a259a1644:topic:09"]) <= {r["knowledge_id"] for r in rows}
    assert "typed-v3:adm:40:topic:31/population_total" in {r["knowledge_id"] for r in rows}
    assert {"typed-v3:poi:thanh-toan-covered-bridge:topic:27","typed-v3:poi:local:cu-chi:topic:09","typed-v3:adm:40:topic:31/ethnic_composition","typed-v3:adm:08:topic:19","typed-v3:adm:44:topic:26"} <= {r["knowledge_id"] for r in rows}
    assert {"typed-v3:person:phan-boi-chau:topic:15","typed-v3:person:phan-chau-trinh:topic:15","typed-v3:person:nguyen-thi-thu:topic:15","typed-v3:person:gia-long:topic:15","typed-v3:dynasty:nha-ly:topic:11"} <= {r["knowledge_id"] for r in rows}
    assert {"typed-v3:food:bun-bo-hue:topic:26/origin","typed-v3:food:bun-bo-hue:topic:26/ingredients","typed-v3:food:bun-bo-hue:topic:26/food_preparation","typed-v3:person:nguyen-du:topic:15"} <= {r["knowledge_id"] for r in rows}
    assert {"typed-v3:dynasty:nha-nguyen:topic:11","typed-v3:person:nguyen-trai:topic:15","typed-v3:event:giong-soc-son:topic:19","typed-v3:belief:tho-mau-tam-phu:topic:20"} <= {r["knowledge_id"] for r in rows}
    ids={r["knowledge_id"] for r in load_typed_claims()}
    assert {r["knowledge_id"] for r in rows} <= ids
    staged=json.loads((ROOT/"data/staging/beta3/typed_knowledge_seed_v3.json").read_text())["records"]
    assert not (ids & ({r["knowledge_id"] for r in staged}-{r["knowledge_id"] for r in rows}))
    for row in rows:
        assert row["status"]=="VERIFIED" and row["publication_status"]=="APPROVED_FOR_PUBLICATION"
        assert row["sources"] and row["provenance"]

def test_production_answer_uses_published_history(monkeypatch):
    production(monkeypatch)
    engine=ConversationIntelligenceEngine()
    result=engine.answer("Lịch sử Mỹ Sơn",allow_inline_research=False)
    assert result.get("cognition")
    assert any(r.get("entity_id")=="dst:my-son" and r.get("claim_key")=="topic:09" and r.get("claim_ids") for r in result["knowledge_evidence"])
    assert "Chăm Pa" in result["answer"]
    snapshot = {r["knowledge_id"]:r for r in load_typed_claims()}
    used = [r for r in result["knowledge_evidence"]
            if r.get("entity_id")=="dst:my-son" and r.get("claim_key")=="topic:09"
            and r.get("claim_ids")]
    assert used
    for row in used:
        assert {r["knowledge_id"] for r in row["claim_revisions"]} == set(row["claim_ids"])
        for ref in row["claim_revisions"]:
            expected = snapshot[ref["knowledge_id"]]
            assert expected["entity_id"] == row["entity_id"]
            assert expected["topic_id"] == row["claim_key"]
            revision = expected.get("revision")
            assert ref["revision"] == (revision if type(revision) is int and revision>0 else None)

def test_operational_specialist_not_replaced(monkeypatch):
    production(monkeypatch)
    engine=ConversationIntelligenceEngine()
    assert engine._published_cognition_answer("Thời tiết Mỹ Sơn","WEATHER",["WEATHER"],[]) is None

def test_published_path_has_no_empty_answer_override(monkeypatch):
    production(monkeypatch)
    engine=ConversationIntelligenceEngine()
    assert engine._published_cognition_answer("Tên địa điểm QA không xác định","GENERAL_QA",[],[]) is None


def test_explicit_cultural_dimensions_are_preserved():
    engine = ConversationIntelligenceEngine()
    cases = [
        ("Hà Giang có những dân tộc nào sinh sống và lễ hội nào đặc sắc?", "FESTIVAL", {"people", "festival"}),
        ("Lễ hội và ẩm thực Huế", "FESTIVAL", {"festival", "food"}),
        ("Những danh nhân và lễ hội Nghệ An", "PEOPLE", {"people", "festival"}),
        ("Lịch sử và văn hóa Hội An", "HISTORY", {"history", "culture"}),
    ]
    for query, primary, expected in cases:
        contract = engine._query_contract(query, primary, [])
        assert expected <= set(contract["requested_dimensions"]), query
    assert engine._query_contract("Giá vé Đại Nội Huế", "PRICE", [])["requested_dimensions"] == ["price"]


def test_demographic_composition_uses_dated_exact_evidence(monkeypatch):
    from knowledge_cognition import _typed_value
    # Synthetic claims test the schema, not actual local statistics.
    entity = {"entity_id": "qa:province", "entity_type": "PROVINCE", "name": "Địa phương mẫu"}
    facet = "topic:31/ethnic_composition"
    url = "https://example.invalid/statistics"
    row = {"knowledge_id": "qa:composition", "entity_id": entity["entity_id"],
           "topic_id": facet, "status": "VERIFIED", "publication_status": "APPROVED_FOR_PUBLICATION",
           "as_of": "2019", "scope": "Địa giới tại năm 2019", "value": "Dữ kiện thành phần mẫu",
           "sources": [url], "provenance": [{"url": url, "source": "QA", "locator": "Bảng mẫu"}]}
    job = {"entity": entity, "facet": facet, "strict": True, "label": "Thành phần dân tộc"}
    rendered = _typed_value(row, job, None)
    assert "Dữ kiện thành phần mẫu" in rendered and "2019" in rendered and "Địa giới" in rendered
    for invalid in (dict(row, status="CANDIDATE"), dict(row, entity_id="qa:other"),
                    dict(row, sources=[]), dict(row, as_of=""), dict(row, scope=""),
                    dict(row, value=19), dict(row, topic_id="topic:31/ethnic_count")):
        assert _typed_value(invalid, job, None) == ""
    assert _typed_value(row, job, "2025") == ""
    assert _typed_value(row, job, "2019") == rendered
    festival = {"entity": entity, "facet": "topic:19", "label": "Lễ hội", "strict": False}
    monkeypatch.setattr("knowledge_cognition._typed_index", lambda: (
        {entity["entity_id"]}, {(entity["entity_id"], facet): (row,)}))
    result = synthesize({"action": "LOOKUP", "jobs": [job, festival],
                         "topics": [facet, "topic:19"], "scope_mode": "SHARED", "duration_minutes": None})
    assert result["data_status"] == "PARTIAL" and not result["cognition"]["complete"]
    assert {c["topic_id"]: c["status"] for c in result["cognition"]["coverage"]} == {facet: "AVAILABLE", "topic:19": "MISSING"}
    assert "2019" in result["answer"] and "Lễ hội" in result["answer"]


def test_food_short_facets_keep_exact_subject_scope(monkeypatch):
    monkeypatch.setattr("knowledge_cognition._typed_index", lambda: (set(), {}))
    for query, expected in [
        ("Nguyên liệu Bún bò Huế", {"topic:26/ingredients"}),
        ("Cách chế biến Bún bò Huế", {"topic:26/food_preparation"}),
        ("Nguồn gốc Bún bò Huế", {"topic:26/origin"}),
        ("Nguyên liệu và cách chế biến Bún bò Huế",
         {"topic:26/ingredients", "topic:26/food_preparation"}),
    ]:
        recognized = recognize(query)
        plan = plan_query(query, recognized, "FOOD")
        assert plan is not None, query
        assert {job["facet"] for job in plan["jobs"]} == expected, query
        assert all(job["entity"]["entity_type"] == "FOOD" for job in plan["jobs"])
        assert all(job["strict"] for job in plan["jobs"])
    query = "Nguồn gốc tên gọi Bún bò Huế"
    plan = plan_query(query, recognize(query), "FOOD")
    assert "topic:10" in plan["topics"]
    assert "topic:26/origin" not in plan["topics"]


def test_famous_people_question_selects_biography_facet():
    from knowledge_cognition import _facets
    assert "topic:15" in _facets("nhân vật nổi tiếng trong lịch sử")
    assert "topic:15" in _facets("những nhân vật tiêu biểu")
    assert "topic:15" not in _facets("địa điểm nổi tiếng")


def test_reviewed_tourism_relations_share_evidence_contract(monkeypatch):
    from knowledge_synthesis import reviewed_pair_links
    from cognitive_evidence_bridge import typed_review
    url = "https://example.invalid/fixture"
    for kind, topic in (
        ("PERSON_BIRTHPLACE", "topic:15"),
        ("PERSON_HOMETOWN", "topic:15"),
        ("PERSON_MEMORIAL_SITE", "topic:15"),
        ("FOOD_ORIGIN_PLACE", "topic:26/origin"),
        ("FESTIVAL_COMMUNITY", "topic:19"),
        ("FESTIVAL_LOCATION", "topic:19"),
    ):
        a = {"entity_id": "qa:a", "name": "Đối tượng A"}
        b = {"entity_id": "qa:b", "name": "Đối tượng B"}
        link = {"target_entity_id": "qa:b", "relation_type": kind,
                "review_status": "ANNOTATED_EXISTING_REVIEWED_CLAIM",
                "excerpt": "Dữ kiện quan hệ mẫu"}
        row = {"entity_id": "qa:a", "topic_id": topic, "knowledge_id": "qa:claim",
               "status": "VERIFIED", "value": "Dữ kiện quan hệ mẫu",
               "sources": [url], "provenance": [{"source": "QA", "url": url, "locator": "p1"}],
               "relation_links": [link]}
        facts, conflicts = reviewed_pair_links([row], "qa:a", "qa:b")
        assert len(facts) == 1 and conflicts == 0 and facts[0]["relation_type"] == kind
        monkeypatch.setattr("knowledge_cognition._typed_index", lambda: (
            {"qa:a"}, {("qa:a", topic): (row,)}))
        output = synthesize({"action": "RELATION", "pair_subjects": [a, b]})
        assert typed_review(output)["matrix"][0]["state"] == "PARTIAL_TRACEABLE"
        assert not output["cognition"]["complete"]
        for invalid in (dict(link, target_entity_id="qa:c"), dict(link, excerpt="Không có trong nguồn"),
                        dict(link, review_status="CANDIDATE"), dict(link, relation_type="UNREVIEWED_KIND")):
            assert reviewed_pair_links([dict(row, relation_links=[invalid])], "qa:a", "qa:b") == ([], 0)
        assert reviewed_pair_links([dict(row, status="CANDIDATE")], "qa:a", "qa:b") == ([], 0)
        assert reviewed_pair_links([dict(row, sources=[])], "qa:a", "qa:b") == ([], 0)


def test_province_lookup_normalizes_unicode_and_spacing_without_folding_names():
    import unicodedata
    from province_data import PROVINCES_CURRENT, resolve_province
    for province in PROVINCES_CURRENT:
        name = province["name"]
        assert resolve_province(name)["code"] == province["code"]
        variant = unicodedata.normalize("NFD", "  ".join(name.upper().split()))
        assert resolve_province("\t" + variant + "\n")["code"] == province["code"]
        assert resolve_province(province["slug"])["code"] == province["code"]
    assert resolve_province("   ") is None
    assert resolve_province("Địa phương QA không tồn tại") is None
    # Explicit old labels remain searchable for current administrative lookup,
    # not proof that historical measurements share the current boundaries.
    assert resolve_province(" Hà  Giang ")["code"] == resolve_province("Tỉnh Tuyên Quang")["code"]
    assert resolve_province(" Quảng  Bình ")["code"] == resolve_province("Tỉnh Quảng Trị")["code"]


def test_display_preserves_distinct_event_years_and_removes_true_duplicates():
    from knowledge_synthesis import render_sections
    fact = {"value": "Sự kiện minh họa", "event_year": 1901}
    later = dict(fact, event_year=1902)
    first = {"entity_id": "qa:a", "subject": "Đối tượng A", "label": "Lịch sử",
             "facet": "topic:09", "facts": [fact, dict(fact), later]}
    second = {"entity_id": "qa:a", "subject": "Đối tượng A", "label": "Văn hóa",
              "facet": "topic:18", "facts": [dict(fact)]}
    for action in ("LOOKUP", "COMPARE"):
        answer = "\n".join(render_sections({"action": action}, [first, second]))
        assert answer.count("1901: Sự kiện minh họa") == 1
        assert answer.count("1902: Sự kiện minh họa") == 1
        assert "Nội dung đã trình bày ở mục Lịch sử." in answer
        assert "Văn hóa" in answer


def test_public_answer_uses_direct_vietnamese_operational_wording():
    from conversation_engine import _clean_user_answer
    result = _clean_user_answer([
        "HDVIA đã dùng dữ liệu thời tiết của chính hành trình để trả lời:",
        "HDVIA đã tạo phương án dự phòng theo ngày trong phần Dự phòng của kết quả phân tích.",
        "Huế: Có mưa nhẹ.",
        "Chưa có đủ dữ liệu để xác nhận giờ mở cửa.",
    ])
    assert result == [
        "Thời tiết theo hành trình:",
        "Xem phương án dự phòng theo từng ngày ở phần Dự phòng.",
        "Huế: Có mưa nhẹ.",
        "Chưa có đủ dữ liệu để xác nhận giờ mở cửa.",
    ]


@pytest.mark.usefixtures("model_research_stop")
def test_review_hold_survives_missing_candidate_id(tmp_path):
    from knowledge_claims import requires_curator_review
    from research_brain import ResearchBrain
    from knowledge_promotion_engine import KnowledgePromotionEngine
    from internet_acquisition_pipeline import run
    from types import SimpleNamespace
    base = {"entity_id": "qa:entity", "entity": "Đối tượng thử nghiệm",
            "question": "Nguồn gốc?", "domain": "CULTURE", "topic_id": "topic:10"}
    evidence = {"status": "VERIFIED", "selected": {"value": "Dữ kiện mẫu"}}
    collector = SimpleNamespace(collect=lambda task, limit: {"sources": [], "observations": []})
    validator = SimpleNamespace(validate_observations=lambda observations: {})
    assessor = SimpleNamespace(assess=lambda observations, domain: evidence)
    promoter = KnowledgePromotionEngine(tmp_path)
    for hold in ({"publication_policy": "REVIEW_REQUIRED"},
                 {"publication_status": "REVIEW_REQUIRED"},
                 {"identity_resolution_status": "UNRESOLVED"},
                 {"candidate_status": "PENDING_ENTITY_RESOLUTION"},
                 {"curator_approved_for_publication": False}):
        task = ResearchBrain().plan([{**base, **hold}], max_tasks=1)[0]
        assert requires_curator_review(task)
        assert promoter.promote(task, evidence)["reason"] == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
        output = run(task, collector, validator, assessor, promoter)
        assert output["promotion"]["reason"] == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
        assert output["state"] == "CANDIDATE_REVIEW"
        assert not promoter.path.exists()
    assert not requires_curator_review(base)
    assert not requires_curator_review({**base, "candidate_id": "qa:entity",
        "identity_resolution_status": "SAME_ENTITY_CONFIRMED",
        "curator_approved_for_publication": True})
    assert requires_curator_review({**base, "publication_policy": "REVIEW_REQUIRED",
        "identity_resolution_status": "SAME_ENTITY_CONFIRMED",
        "curator_approved_for_publication": True})


def test_reviewed_second_batch_answers_without_preview(monkeypatch):
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    for query, eid, topic in (
        ("Lịch sử Nhà Nguyễn", "dynasty:nha-nguyen", "topic:11"),
        ("Tiểu sử Nguyễn Trãi", "person:nguyen-trai", "topic:15"),
        ("Lễ hội Gióng ở Sóc Sơn", "event:giong-soc-son", "topic:19"),
        ("Tín ngưỡng thờ Mẫu Tam phủ", "belief:tho-mau-tam-phu", "topic:20"),
    ):
        plan = plan_query(query, recognize(query), "GENERAL_QA")
        assert plan is not None, query
        answer = synthesize(plan)
        assert any(e.get("entity_id") == eid and e.get("claim_key") == topic
                   and e.get("status") == "VERIFIED" and e.get("claim_ids")
                   for e in answer["knowledge_evidence"]), query


def test_reviewed_third_batch_answers_without_preview(monkeypatch):
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    for query, eid, topic in (
        ("Bún bò Huế có nguồn gốc từ đâu?", "food:bun-bo-hue", "topic:26/origin"),
        ("Bun bo Hue co nguon goc tu dau?", "food:bun-bo-hue", "topic:26/origin"),
        ("Nguyên liệu Bún bò Huế gồm những gì?", "food:bun-bo-hue", "topic:26/ingredients"),
        ("Cách chế biến Bún bò Huế thế nào?", "food:bun-bo-hue", "topic:26/food_preparation"),
        ("Cuộc đời Nguyễn Du", "person:nguyen-du", "topic:15"),
    ):
        plan = plan_query(query, recognize(query), "GENERAL_QA")
        assert plan is not None, query
        answer = synthesize(plan)
        assert any(e.get("entity_id") == eid and e.get("claim_key") == topic
                   and e.get("status") == "VERIFIED" and e.get("claim_ids")
                   for e in answer["knowledge_evidence"]), query


def test_reviewed_fourth_batch_answers_without_preview(monkeypatch):
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    for query, eid, topic in (
        ("Sự nghiệp Phan Bội Châu", "person:phan-boi-chau", "topic:15"),
        ("Phan Chau Trinh la ai?", "person:phan-chau-trinh", "topic:15"),
        ("Cuộc đời Nguyễn Thị Thứ", "person:nguyen-thi-thu", "topic:15"),
        ("Vua Gia Long là ai?", "person:gia-long", "topic:15"),
        ("Lịch sử Nhà Lý", "dynasty:nha-ly", "topic:11"),
    ):
        plan = plan_query(query, recognize(query), "GENERAL_QA")
        assert plan is not None, query
        answer = synthesize(plan)
        assert any(e.get("entity_id") == eid and e.get("claim_key") == topic
                   and e.get("status") == "VERIFIED" and e.get("claim_ids")
                   for e in answer["knowledge_evidence"]), query


def test_reviewed_fifth_batch_answers_without_preview(monkeypatch):
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    for query, eid, topic in (
        ("Kiến trúc Cầu ngói Thanh Toàn", "poi:thanh-toan-covered-bridge", "topic:27"),
        ("Lịch sử Địa đạo Củ Chi", "poi:local:cu-chi", "topic:09"),
        ("Tỉnh Nghệ An có những dân tộc nào?", "adm:40", "topic:31/ethnic_composition"),
        ("Lễ hội Tỉnh Tuyên Quang", "adm:08", "topic:19"),
        ("Ẩm thực Tỉnh Quảng Trị", "adm:44", "topic:26"),
    ):
        plan = plan_query(query, recognize(query), "GENERAL_QA")
        assert plan is not None, query
        answer = synthesize(plan)
        assert any(e.get("entity_id") == eid and e.get("claim_key") == topic
                   and e.get("status") == "VERIFIED" and e.get("claim_ids")
                   for e in answer["knowledge_evidence"]), query


def test_reviewed_population_estimate_and_bridge_reference(monkeypatch):
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    rows = json.loads((ROOT / "data/warehouse/typed_knowledge_seed_v3.json").read_text())["records"]
    population = next(r for r in rows if r["knowledge_id"] == "typed-v3:adm:40:topic:31/population_total")
    assert population["value"] == 3497754 and population["as_of"] == "2025"
    assert "Ước tính" in population["scope"]
    query = "Dân số Tỉnh Nghệ An"
    plan = plan_query(query, recognize(query), "GENERAL_QA")
    assert plan is not None
    answer = synthesize(plan)
    assert any(e.get("entity_id") == "adm:40" and e.get("claim_key") == "topic:31/population_total" and e.get("status") == "VERIFIED" and e.get("claim_ids") for e in answer["knowledge_evidence"])
    bridge = next(r for r in rows if r["knowledge_id"] == "typed-v3:poi:thanh-toan-covered-bridge:topic:27")
    from qa.release_reference_cases import BRIDGE_SOURCE
    assert BRIDGE_SOURCE in bridge["sources"] and "cầu gỗ lợp ngói" in bridge["value"]

def test_reviewed_seasonal_batch_real_seed_answers(monkeypatch):
    from selfqa_feedback_loop import offline
    from self_qa_loop import evaluate_case
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH", "0")
    fixture = json.loads((ROOT / "qa/fixtures/seasonal_scoped_review_replay.json").read_text(encoding="utf-8"))
    assert len(fixture["records"]) == 5
    facet = "topic:03/seasonal_tourism"
    with offline():
        engine = ConversationIntelligenceEngine()
        for record in fixture["records"]:
            entity, eid = record["entity"], record["entity_id"]
            q = f"Du khách nên tham quan {entity} vào thời điểm nào?"
            result = engine.answer(q, allow_inline_research=False)
            assert result["data_status"] == "VERIFIED", q
            assert record["value"] in result["answer"], q
            assert any(e.get("entity_id") == eid and e.get("claim_key") == facet
                       and e.get("claim_ids") == [f"typed-v3:{eid}:{facet}"]
                       and set(e.get("source_urls", [])) == {s["url"] for s in record["sources"]}
                       for e in result["knowledge_evidence"]), q
            assert evaluate_case(q, "TOURISM", result)["ok"], q
        result = engine.answer("Du khách nên tham quan Đà Nẵng vào thời điểm nào?", allow_inline_research=False)
        assert result["data_status"] == "VERIFIED"
        assert any(e.get("claim_ids") == ["typed-v3:dst:da-nang:topic:03/seasonal_tourism"] for e in result["knowledge_evidence"])
        assert all(e.get("entity_id") == "dst:da-nang" for e in result["knowledge_evidence"])
    print("REVIEWED_SEASONAL_SEED_REAL_ANSWERS 5/5; no mocked publication; release candidate only")

def test_reviewed_history_batch_exact_subjects(monkeypatch):
    from selfqa_feedback_loop import offline
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH", "0")
    rows = {r["knowledge_id"]: r for r in load_typed_claims()}
    with offline():
        engine = ConversationIntelligenceEngine()
        for name, eid, milestones in (
            ("Đà Nẵng", "dst:da-nang", ("1975", "1/1/1997", "2025")),
            ("Đà Lạt", "dst:da-lat", ("21/6/1893", "20/4/1916", "1976")),
        ):
            cid = f"typed-v3:{eid}:topic:09"
            row = rows[cid]
            q = f"Lịch sử {name}"
            result = engine.answer(q, allow_inline_research=False)
            assert result["data_status"] == "VERIFIED", q
            assert all(mark in result["answer"] for mark in milestones), q
            evidence = result["knowledge_evidence"]
            assert any(e.get("entity_id") == eid and e.get("claim_key") == "topic:09"
                       and cid in e.get("claim_ids", [])
                       and set(e.get("source_urls", [])) == set(row["sources"])
                       for e in evidence), q
            assert all(e.get("entity_id") == eid for e in evidence), q
    print("REVIEWED_HISTORY_SEED_EXACT_SUBJECTS 2/2; candidate only")

def test_reviewed_batch_exact_failed_queries(monkeypatch):
    from selfqa_feedback_loop import offline
    from self_qa_loop import evaluate_case
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH", "0")
    cases = [
        ("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Nẵng?", "HISTORY", "dst:da-nang", "topic:12", "1/1/1997"),
        ("Những nhân vật hoặc sự kiện lịch sử nào gắn với Đà Lạt?", "HISTORY", "dst:da-lat", "topic:12", "20/4/1916"),
        ("Du khách nên tham quan Đà Nẵng vào thời điểm nào?", "TOURISM", "dst:da-nang", "topic:03/seasonal_tourism", "3–5"),
    ]
    with offline():
        engine = ConversationIntelligenceEngine()
        for query, domain, eid, facet, marker in cases:
            result = engine.answer(query, allow_inline_research=False)
            assert result["data_status"] == "VERIFIED", (query, result["answer"])
            assert marker in result["answer"], query
            assert any(e.get("entity_id") == eid and e.get("claim_key") == facet
                       and f"typed-v3:{eid}:{facet}" in e.get("claim_ids", [])
                       and e.get("source_urls") for e in result["knowledge_evidence"]), query
            assert all(e.get("entity_id") == eid for e in result["knowledge_evidence"]), query
            assert evaluate_case(query, domain, result)["ok"], query
    print("REVIEWED_BATCH_EXACT_FAILED_QUERIES 3/3; candidate only")

def test_reviewed_remaining_scoped_knowledge(monkeypatch):
    from selfqa_feedback_loop import offline
    from self_qa_loop import evaluate_case
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH", "0")
    cases = [
        ("Du khách nên tham quan Thành phố Hồ Chí Minh vào thời điểm nào?", "TOURISM", "adm:79", "topic:03/seasonal_tourism", ("đô thị lõi", "tháng 12 đến tháng 4", "không đại diện")),
        ("Du khách nên tham quan Quảng Ngãi vào thời điểm nào?", "TOURISM", "rec:447e8be38c9a259a1644", "topic:03/seasonal_tourism", ("Lý Sơn", "Đăk Ke", "Không áp dụng")),
        ("Những câu hỏi du khách thường hỏi về Quảng Ngãi và cách HDV giải thích chính xác là gì?", "GUIDE", "rec:447e8be38c9a259a1644", "topic:36/site_interpretation", ("Lý Sơn", "Sa Huỳnh", "Măng Đen")),
    ]
    with offline():
        engine = ConversationIntelligenceEngine()
        for query, domain, eid, facet, markers in cases:
            result = engine.answer(query, allow_inline_research=False)
            assert result["data_status"] == "VERIFIED", (query, result["answer"])
            assert all(marker in result["answer"] for marker in markers), query
            assert any(e.get("entity_id") == eid and e.get("claim_key") == facet
                       and f"typed-v3:{eid}:{facet}" in e.get("claim_ids", [])
                       and e.get("source_urls") for e in result["knowledge_evidence"]), query
            assert all(e.get("entity_id") == eid for e in result["knowledge_evidence"]), query
            assert evaluate_case(query, domain, result)["ok"], query
    print("REVIEWED_REMAINING_SCOPED_KNOWLEDGE 3/3; candidate only")

def test_guide_faq_route_is_narrow(monkeypatch):
    from knowledge_cognition import guide_faq_subject
    from selfqa_feedback_loop import offline
    production(monkeypatch)
    with offline():
        engine = ConversationIntelligenceEngine()
        q = "Những câu hỏi du khách thường hỏi về Quảng Ngãi và cách HDV giải thích chính xác là gì?"
        assert guide_faq_subject(q, recognize(q)) == "rec:447e8be38c9a259a1644"
        assert engine._primary_intent(q, engine.detect_intents(q)) == "GUIDE_SCRIPT"
        for other in ("Quảng Ngãi ở đâu?", "Thời tiết Quảng Ngãi hôm nay",
                      "Giá vé tham quan Quảng Ngãi", "Câu hỏi du khách thường hỏi về Quảng Ngãi và Huế",
                      q + " Không cần nói về lịch sử."):
            assert guide_faq_subject(other, recognize(other)) is None, other
        assert engine._primary_intent("Thời tiết Quảng Ngãi hôm nay", ["WEATHER"]) == "WEATHER"


def test_typed_subject_index_preserves_original_order_and_avoids_full_scan(monkeypatch):
    import knowledge_cognition as mod
    claims = tuple({"entity_id": eid, "topic_id": topic, "knowledge_id": str(i)}
                   for i, (eid, topic) in enumerate(
                       [("adm:48", "topic:09"), ("adm:01", "topic:09"),
                        ("adm:48", "topic:18"), ("adm:48", "topic:09")]
                       + [(f"fixture:{n}", "topic:09") for n in range(10404)]))
    monkeypatch.setattr(mod, "load_typed_claims", lambda: claims)
    _, idx = mod._typed_index()
    expected = [r for (eid, _), values in idx.items()
                if eid in {"adm:48", "adm:01"} for r in values]
    def no_scan(self):
        raise AssertionError("Unexpected full pair-index scan")
    monkeypatch.setattr(mod._ClaimPairIndex, "items", no_scan)
    assert mod._typed_subject_rows(idx, ("adm:48", "adm:01")) == expected
    assert [r["knowledge_id"] for r in mod._typed_subject_rows(idx, ("adm:48",))] == ["0", "3", "2"]
    assert mod._typed_subject_rows(idx, ("missing",)) == []
    assert mod._typed_index()[1] is idx


def test_typed_subject_index_rebuilds_when_warehouse_snapshot_changes(monkeypatch):
    import knowledge_cognition as mod
    row = {"entity_id": "adm:48", "topic_id": "topic:09", "knowledge_id": "fixture:one"}
    snapshot = [(row,)]
    monkeypatch.setattr(mod, "load_typed_claims", lambda: snapshot[0])
    _, first = mod._typed_index()
    assert mod._typed_subject_rows(first, ("adm:48",)) == [row]
    snapshot[0] = ({**row, "entity_id": "adm:01"},)
    _, second = mod._typed_index()
    assert second is not first
    assert mod._typed_subject_rows(second, ("adm:48",)) == []
    assert mod._typed_subject_rows(second, ("adm:01",)) == list(snapshot[0])


def test_registry_intent_does_not_hide_explicit_published_province_topic(monkeypatch):
    production(monkeypatch)
    engine = ConversationIntelligenceEngine()
    for query, eid, topic in (
        ("Ẩm thực Tỉnh Quảng Trị", "adm:44", "topic:26"),
        ("Lịch sử Thành phố Huế", "adm:46", "topic:09"),
        ("Lễ hội Tỉnh Tuyên Quang", "adm:08", "topic:19"),
        ("Làng nghề Tỉnh Vĩnh Long", "adm:86", "topic:25"),
    ):
        for primary in ("ADMIN", "GEOGRAPHY"):
            result = engine._published_cognition_answer(query, primary, [primary], [])
            assert result is not None, query
            assert any(r["entity_id"] == eid and r["claim_key"] == topic and r["claim_ids"]
                       for r in result["knowledge_evidence"]), query
            assert any(r["entity_id"] == eid for r in result["subjects"])


def test_registry_specialist_keeps_pure_mixed_and_unsupported_requests(monkeypatch):
    production(monkeypatch)
    engine = ConversationIntelligenceEngine()
    for query in ("Tỉnh Quảng Trị thuộc vùng nào?",
                  "Địa giới hành chính và ẩm thực Tỉnh Quảng Trị",
                  "Địa lý và lịch sử Thành phố Huế",
                  "Kiến trúc Tỉnh Quảng Trị"):
        assert engine._published_cognition_answer(query, "ADMIN", ["ADMIN"], []) is None, query


def test_typed_lookup_preserves_snapshot_and_rejects_unrequested_relation():
    from knowledge_cognition import _typed_value
    from knowledge_synthesis import reviewed_pair_links
    url="https://example.invalid/fixture"
    row={"knowledge_id":"qa:scoped","entity_id":"qa:a","topic_id":"topic:09",
         "status":"VERIFIED","value":"Dữ kiện mẫu","as_of":"2025","scope":"Phạm vi mẫu",
         "sources":[url],"provenance":[{"url":url,"source":"QA","locator":"p1"}]}
    job={"entity":{"entity_id":"qa:a"},"facet":"topic:09"}
    value=_typed_value(row,job,None)
    assert "mốc: 2025" in value and "phạm vi: Phạm vi mẫu" in value
    related=dict(row,related_entity_id="qa:b",
                 provenance=[dict(row["provenance"][0],related_entity_id="qa:b")])
    assert _typed_value(related,job,None)==""
    related["relation_links"]=[{"target_entity_id":"qa:c","relation_type":"HISTORICAL_ASSOCIATION",
                                "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM","excerpt":"Dữ kiện mẫu"}]
    assert reviewed_pair_links([related],"qa:a","qa:c")==([],0)
    related["relation_links"][0]["target_entity_id"]="qa:b"
    assert len(reviewed_pair_links([related],"qa:a","qa:b")[0])==1


def test_hanoi_review_packet_isolated_answer_rehearsal(monkeypatch):
    """Exercise the actual typed answer path with a hypothetical approved
    snapshot; this is not approval, public ingestion or formal acceptance."""
    import knowledge_cognition as mod
    from knowledge_claims import has_public_evidence
    from selfqa_feedback_loop import offline
    from self_qa_loop import evaluate_case
    fixture=json.loads((ROOT/"qa/fixtures/selfqa_historical_pointers_2026_12_12.json").read_text())
    row=next(e for e in fixture["entries"] if e["subject"]=="Hà Nội")
    packet=row["review_packet"]
    assert packet["publication_authorized"] is False
    assert packet["entity_id"]==row["expected_entity_id"]
    eid=packet["entity_id"]
    claims=[]
    for c in row["fact_candidates"]:
        assert c["verified"] is False and c["publication_authorized"] is False
        assert c["access"]=="FULL_TEXT" and c["corroboration"][0]["access"]=="FULL_TEXT"
        proof=[(c["source_url"],c["locator"])]+[(r["url"],r["locator"]) for r in c["corroboration"]]
        claims.append({"knowledge_id":"qa:hanoi-review:"+str(c["claim_index"]),
            "entity_id":eid,"topic_id":packet["topic_id"],"entity":"Hà Nội",
            "claim_slot":"milestone:"+c["period"],"event_year":int(c["period"]),
            "value":c["fact"],"scope":row["scope"],"status":"CANDIDATE",
            "publication_status":"REVIEW_REQUIRED",
            "sources":[url for url,_ in proof],
            "provenance":[{"url":url,"source":"QA reviewed source pointer","locator":locator}
                          for url,locator in proof]})
    assert all(not has_public_evidence(r) for r in claims)
    assert not {r["knowledge_id"] for r in claims} & {r["knowledge_id"] for r in load_typed_claims()}
    query=row["question"]
    with offline():
        rec=recognize(query)
        assert len(rec["entities"])==1 and rec["entities"][0]["entity_id"]==eid
        monkeypatch.setattr(mod,"_typed_index",lambda: ({eid},{(eid,"topic:09"):tuple(claims)}))
        plan=plan_query(query,rec,"HISTORY")
        assert plan and any(j["facet"]=="topic:09" and j["entity"]["entity_id"]==eid for j in plan["jobs"])
        held=synthesize(plan)
        assert not any(e.get("claim_ids") for e in held["knowledge_evidence"])
        # The following in-memory substitution is a hypothetical post-review
        # snapshot only. Never modify the fixture or real warehouse.
        approved=tuple(dict(r,status="VERIFIED",publication_status="APPROVED_FOR_PUBLICATION") for r in claims)
        monkeypatch.setattr(mod,"_typed_index",lambda: ({eid},{(eid,"topic:09"):approved}))
        result=synthesize(plan)
        evidence=[e for e in result["knowledge_evidence"] if e.get("claim_ids")]
        assert {e["event_year"] for e in evidence}=={1010,1831,1888,1954}
        assert all(e["entity_id"]==eid and e["source_urls"] for e in evidence)
        positions=[result["answer"].index(str(y)) for y in (1010,1831,1888,1954)]
        assert positions==sorted(positions)
        assert all(r["status"]=="CANDIDATE" for r in claims)


def test_synthesis_revisions_and_chronology_are_not_erased():
    from knowledge_synthesis import collect_facet
    base={"knowledge_id":"qa:a","entity_id":"qa:place","topic_id":"topic:09",
          "value":"Dữ kiện mẫu","event_year":1901,"claim_slot":"milestone",
          "revision":2}
    second={**base,"knowledge_id":"qa:b","revision":3}
    facts,conflicts=collect_facet([base,second],lambda row:row["value"],"topic:09")
    assert not conflicts and len(facts)==1
    assert facts[0]["event_year"]==1901
    assert facts[0]["claim_revisions"]==[
        {"knowledge_id":"qa:a","revision":2},{"knowledge_id":"qa:b","revision":3}]
    facts,conflicts=collect_facet([base,{**second,"event_year":1902}],lambda row:row["value"],"topic:09")
    assert not facts and conflicts==["milestone"]
    facts,conflicts=collect_facet([base,{**second,"event_year":1902,"claim_slot":"milestone:next"}],
                                lambda row:row["value"],"topic:09")
    assert not conflicts and [f["event_year"] for f in facts]==[1901,1902]

def test_natural_food_questions_select_reviewed_facets():
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query, synthesize
    cases = [
        ("Bún bò Huế có nguồn gốc và đặc trưng gì?", {"topic:26/origin","topic:26/ingredients","topic:26/food_preparation"}),
        ("Bún bò Huế thường ăn kèm gì?", {"topic:26/ingredients"}),
        ("Bún bò Huế có thành phần gì?", {"topic:26/ingredients"}),
    ]
    for query, expected in cases:
        plan = plan_query(query, recognize(query), "FOOD")
        assert set(plan["topics"]) == expected
        result = synthesize(plan)
        assert set(row["claim_key"] for row in result["knowledge_evidence"]) == expected
        assert all(row["entity_id"] == "food:bun-bo-hue" and row["source_urls"] for row in result["knowledge_evidence"])
        assert "ruốc Huế" in result["answer"]


def test_national_reviewed_heritage_compilation_and_answer_consumption(monkeypatch):
    from reviewed_heritage_claims import compile_reviewed_claims, REVIEW
    from knowledge_claims import has_public_evidence
    from selfqa_feedback_loop import offline
    from copy import deepcopy
    import pytest
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","file")
    rows=compile_reviewed_claims()
    seed=json.loads((ROOT/"data/warehouse/typed_knowledge_seed_v3.json").read_text())["records"]
    assert rows==[r for r in seed if r["knowledge_id"].endswith(":heritage-register-20261214")]
    assert len(rows)==34 and all(has_public_evidence(r) for r in rows)
    packet=json.loads(REVIEW.read_text(encoding="utf8"))
    changed=deepcopy(packet)
    changed["records"][0]["decision_number"]="FAKE"
    with pytest.raises(ValueError):
        compile_reviewed_claims(changed)
    with offline():
        engine=ConversationIntelligenceEngine()
        for row in rows:
            query="Văn hóa "+row["entity"]
            result=engine._published_cognition_answer(query,"CULTURE",["CULTURE"],[])
            assert result is not None, query
            assert any(e["entity_id"]==row["entity_id"] and row["knowledge_id"] in e["claim_ids"]
                       for e in result["knowledge_evidence"]), query


def test_reviewed_answer_route_enabled_in_guarded_shared_qa_only(monkeypatch):
    from conversation_engine import _published_cognition_enabled
    settings={"VERCEL_ENV":"qa","GITHUB_ACTIONS":"true",
              "GITHUB_REPOSITORY":"thanhhaitk01/hdvia","GITHUB_EVENT_NAME":"pull_request",
              "GITHUB_HEAD_REF":"qa/issue-59-release-gate","GITHUB_RUN_ATTEMPT":"1",
              "HDVIA_INTEGRATED_LIVE_QA":"1","HDVIA_INTEGRATED_SHARED_QA":"1",
              "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres",
              "HDVIA_BETA3_COGNITION_PREVIEW":"0","HDVIA_PREVIEW_TYPED_SEED":"0",
              "HDVIA_INTEGRATED_QA_SERVICE_PORT":"39123",
              "HDVIA_QA_KNOWLEDGE_DATABASE_URL":"host=127.0.0.1 port=39123 dbname=hdvia_integrated_qa user=hdvia_test password=hdvia_ci_fixture_only",
              "HDVIA_PUBLISHED_COGNITION":"1",
              "HDVIA_AUTOMATION_STOP":"0"}
    for key in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL"):
        monkeypatch.delenv(key,raising=False)
    for key,value in settings.items():
        monkeypatch.setenv(key,value)
    assert _published_cognition_enabled()
    for key,value in settings.items():
        monkeypatch.setenv(key,"invalid")
        assert not _published_cognition_enabled(),key
        monkeypatch.setenv(key,value)
    monkeypatch.setenv("DATABASE_URL","postgresql://example.invalid/other")
    assert not _published_cognition_enabled()
    monkeypatch.delenv("DATABASE_URL")
    monkeypatch.setenv("VERCEL_ENV","preview")
    assert not _published_cognition_enabled()
    monkeypatch.setenv("VERCEL_ENV","production")
    assert _published_cognition_enabled()
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION","0")
    assert not _published_cognition_enabled()


def test_reviewed_heritage_depth_facets_exact_consumption(monkeypatch):
    from reviewed_heritage_claims import compile_reviewed_depth_claims
    from selfqa_feedback_loop import offline
    from knowledge_cognition import BY_ID
    production(monkeypatch)
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","file")
    rows=compile_reviewed_depth_claims()
    assert len(rows)==24 and len({r["entity_id"] for r in rows})==18
    seed=json.loads((ROOT/"data/warehouse/typed_knowledge_seed_v3.json").read_text())["records"]
    assert rows==[r for r in seed if r["knowledge_id"].endswith((":heritage-depth-20261214",":heritage-depth-20261215"))]
    assert {r["entity_id"] for r in rows if r["knowledge_id"].endswith("20261215")}=={"adm:01","adm:15","adm:24","adm:25","adm:46","adm:48","adm:51","adm:68","adm:82","adm:91","adm:92"}
    with offline():
        engine=ConversationIntelligenceEngine()
        for row in rows:
            query=BY_ID[row["topic_id"]][2][0]+" "+row["entity"]
            result=engine._published_cognition_answer(query,"CULTURE",["CULTURE"],[])
            assert result is not None,query
            assert any(e["entity_id"]==row["entity_id"] and e["claim_key"]==row["topic_id"]
                       and row["knowledge_id"] in e["claim_ids"] for e in result["knowledge_evidence"]),query


def test_catalog_reference_is_explicitly_incomplete_alongside_reviewed_fact(monkeypatch):
    entity={"entity_id":"qa:destination","name":"Điểm mẫu","catalog":{"culture":"Văn hóa mẫu"}}
    def fake_collect(rows,value_for_row,facet):
        if facet=="topic:09":
            return ([{"slot":"history","value":"Dữ kiện lịch sử mẫu","event_year":None,
                "claim_ids":["qa:history"],"claim_revisions":[{"knowledge_id":"qa:history","revision":1}],
                "source_urls":["https://example.invalid/history"],"source":"HDVIA Verified Knowledge Warehouse"}],[])
        return [],[]
    monkeypatch.setattr("knowledge_cognition._typed_index",lambda: ({"qa:destination"},{}))
    monkeypatch.setattr("knowledge_cognition.collect_facet",fake_collect)
    monkeypatch.setattr("knowledge_sync_engine.confirm_cognition_selection",lambda *a,**kw:True)
    result=synthesize({"action":"LOOKUP","jobs":[{"entity":entity,"facet":"topic:09","label":"Lịch sử","strict":True},
                    {"entity":entity,"facet":"topic:18","label":"Văn hóa","strict":False}],
                    "topics":["topic:09","topic:18"],"scope_mode":"SHARED","duration_minutes":None})
    assert result["data_status"]=="PARTIAL" and not result["cognition"]["complete"]
    assert "mới có thông tin tham khảo" in result["answer"]
    assert {x["claim_key"]:x["status"] for x in result["knowledge_evidence"]}=={"topic:09":"VERIFIED","topic:18":"REFERENCE"}


def test_quantified_local_people_full_answer_path(monkeypatch):
    """Exercise the real conversation route with a detached synthetic claim view."""
    from collections import Counter
    import conversation_engine as engine_module
    import knowledge_layer
    from selfqa_feedback_loop import offline
    from qa.evidence_assessment import assess_evidence
    from datetime import datetime, timezone
    production(monkeypatch)
    # Process-local fixtures only; no real worker, network, database or STOP change.
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    monkeypatch.setenv("HDVIA_ANSWER_RECOVERY", "1")
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH", "0")
    monkeypatch.setattr(engine_module, "shared_knowledge_authority", lambda: True)
    url = "https://example.invalid/qa"
    def fixture(topic, i):
        person = topic == "topic:15"
        subject = ("Nhân vật mẫu " if person else "Cộng đồng mẫu ") + str(i)
        return {"knowledge_id": f"qa:local:{topic}:{i}", "revision": 1,
                "entity_id": "dst:hue", "entity": "Huế", "topic_id": topic,
                "domain": "HISTORY" if person else "PEOPLE",
                "claim_slot": ("person:" if person else "community:") + str(i),
                "claim_subject": subject, "value": subject + " là dữ kiện giả lập.",
                "status": "VERIFIED", "publication_authorized": True,
                "publication_status": "APPROVED_FOR_PUBLICATION",
                "sources": [url], "provenance": [{"url": url, "source": "QA", "locator": "fixture"}]}
    rows = [fixture(t, i) for t in ("topic:15", "topic:17") for i in range(1, 4)]
    view = []
    monkeypatch.setattr(knowledge_layer, "load_typed_claims", lambda: tuple(view))
    monkeypatch.setattr("qa.frozen_answer_scope.review_claims",
                        lambda: {r["knowledge_id"]: r for r in view})
    query = "Hãy nêu hai nhân vật và một cộng đồng cụ thể ở Huế."
    with offline():
        for available, status, counts in (
            (rows, "VERIFIED", {"topic:15": 2, "topic:17": 1}),
            ([rows[0], rows[3]], "PARTIAL", {"topic:15": 1, "topic:17": 1}),
            (rows[3:], "PARTIAL", {"topic:17": 1}),
        ):
            view[:] = available
            result = ConversationIntelligenceEngine().answer(query, allow_inline_research=False)
            assert result["data_status"] == status, result
            assert Counter(e["claim_key"] for e in result["knowledge_evidence"]) == counts
            assert all(e["entity_id"] == "dst:hue" for e in result["knowledge_evidence"])
            issue = assess_evidence(query, "PEOPLE", result, "STABLE_KNOWLEDGE",
                                    datetime.now(timezone.utc))
            if status == "VERIFIED":
                assert issue is None, issue
            else:
                assert issue is not None
