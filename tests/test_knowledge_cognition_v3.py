import pytest
from unittest.mock import Mock
from conversation_engine import ConversationIntelligenceEngine
from knowledge_cognition import plan_query, synthesize, FACETS
from knowledge_recognition import recognize

@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH","0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH","0")

def test_all_40_taxonomy_topics_addressable():
    assert {f[0].split("/")[0] for f in FACETS if f[0].startswith("topic:")}=={f"topic:{i:02}" for i in range(1,41)}

def test_history_and_culture_both_covered():
    r=ConversationIntelligenceEngine().answer("Giới thiệu lịch sử và văn hóa Huế cho hướng dẫn viên du lịch.")
    assert r["cognition"]["fulfilled"]==r["cognition"]["total"]==2,r
    assert "Lịch sử:" in r["answer"] and "Văn hóa:" in r["answer"]
    assert r["data_status"]=="VERIFIED"

def test_four_topic_overview_never_marks_incomplete_as_verified():
    r=ConversationIntelligenceEngine().answer("Giới thiệu tổng quan địa lý, lịch sử, kinh tế và du lịch Đà Nẵng.")
    c=r["cognition"]
    assert {"topic:01","topic:09","topic:28","overview"}<=set(c["topics"])
    assert r["data_status"]=="PARTIAL" and not c["complete"]
    assert "Kinh tế" in r["answer"] and "Địa lý" in r["answer"]

def test_population_and_ethnic_count_distinct_and_no_guesses():
    r=ConversationIntelligenceEngine().answer("Huế có bao nhiêu dân số và bao nhiêu dân tộc cùng sinh sống?")
    assert set(r["cognition"]["topics"])=={"topic:31/population_total","topic:31/ethnic_count"}
    assert r["data_status"]=="UNKNOWN" and r["cognition"]["fulfilled"]==0

def test_demography_does_not_reuse_general_culture():
    r=ConversationIntelligenceEngine().answer("Mật độ dân số Huế là bao nhiêu?")
    assert r["cognition"]["topics"]==["topic:31/population_density"]
    assert r["data_status"]=="UNKNOWN"

def test_split_clauses_do_not_cross_assign_topics():
    r=ConversationIntelligenceEngine().answer("Lịch sử Huế và ẩm thực Hội An")
    c=r["cognition"]
    assert c["scope_mode"]=="CLAUSE"
    assert {(x["subject"],x["topic_id"]) for x in c["coverage"]}=={("Huế","topic:09"),("Hội An","topic:26")}

def test_comparison_applies_same_topic_to_each_subject():
    r=ConversationIntelligenceEngine().answer("So sánh lịch sử Huế và Hội An")
    c=r["cognition"]
    assert c["action"]=="COMPARE"
    assert {(x["subject"],x["topic_id"]) for x in c["coverage"]}=={("Huế","topic:09"),("Hội An","topic:09")}

def test_script_requested_duration_never_overclaims():
    r=ConversationIntelligenceEngine().answer("Hãy viết bài thuyết minh 5 phút về phố cổ Hội An.")
    assert r["cognition"]["action"]=="GUIDE_SCRIPT" and r["cognition"]["duration_minutes"]==5
    assert "chưa phải bài thuyết minh đầy đủ 5 phút" in r["answer"]
    assert not r["cognition"]["complete"]

def test_named_person_only_uses_exact_typed_claim(monkeypatch):
    import knowledge_cognition as m
    rows=[{"entity_id":"dst:hue","topic_id":"topic:15","status":"VERIFIED","value":"Sai đối tượng","provenance":[{}],"sources":["s"]},
          {"entity_id":"person:nguyen-du","topic_id":"topic:15","status":"VERIFIED","value":"Dữ kiện QA giả lập về Nguyễn Du.","provenance":[{"source":"QA"}],"sources":["QA"]}]
    monkeypatch.setattr(m,"load_typed_claims",lambda:rows)
    r=ConversationIntelligenceEngine().answer("Cuộc đời và sự nghiệp Nguyễn Du")
    assert "Dữ kiện QA giả lập" in r["answer"] and "Sai đối tượng" not in r["answer"]
    assert r["places"]==[] and r["data_status"]=="VERIFIED"

def test_wrong_topic_and_reference_are_not_accepted(monkeypatch):
    import knowledge_cognition as m
    monkeypatch.setattr(m,"load_typed_claims",lambda:[
        {"entity_id":"person:nguyen-du","topic_id":"topic:15","status":"REFERENCE","value":"Không duyệt","provenance":[{}],"sources":["s"]},
        {"entity_id":"person:nguyen-du","topic_id":"topic:26","status":"VERIFIED","value":"Sai chủ đề","provenance":[{}],"sources":["s"]}])
    r=ConversationIntelligenceEngine().answer("Cuộc đời Nguyễn Du")
    assert r["data_status"]=="UNKNOWN" and "Không duyệt" not in r["answer"] and "Sai chủ đề" not in r["answer"]

def test_typed_counts_require_year_scope_and_exact_identity(monkeypatch):
    import knowledge_cognition as m
    base={"entity_id":"dst:hue","topic_id":"topic:31/population_total","status":"VERIFIED","value":123456,"provenance":[{"source":"QA"}],"sources":["QA"]}
    monkeypatch.setattr(m,"load_typed_claims",lambda:[base])
    q="Dân số Huế năm 2025 là bao nhiêu?"
    assert ConversationIntelligenceEngine().answer(q)["data_status"]=="UNKNOWN"
    monkeypatch.setattr(m,"load_typed_claims",lambda:[{**base,"as_of":"2025","scope":"Phạm vi QA giả lập"}])
    r=ConversationIntelligenceEngine().answer(q)
    assert "120 nghìn người" in r["answer"] and "2025" in r["answer"] and r["data_status"]=="VERIFIED"
    assert ConversationIntelligenceEngine().answer(q.replace("2025","2024"))["data_status"]=="UNKNOWN"

def test_operational_routing_remains_specialist():
    q="Dự báo thời tiết 7 ngày Hà Nội và Hạ Long"
    assert plan_query(q,recognize(q),"WEATHER") is None
    q="Lập hành trình 3 ngày Đà Nẵng - Hội An - Huế"
    assert plan_query(q,recognize(q),"ITINERARY") is None

def test_origin_and_customs_require_specific_evidence():
    r=ConversationIntelligenceEngine().answer("Giới thiệu nguồn gốc và đặc trưng ẩm thực Ninh Bình.")
    assert {"topic:26","topic:26/origin"}<=set(r["cognition"]["topics"])
    assert r["data_status"]!="VERIFIED"
    r=ConversationIntelligenceEngine().answer("Văn hóa và phong tục Huế")
    assert "topic:18/customs" in r["cognition"]["topics"] and r["data_status"]=="PARTIAL"

def test_explicit_exclusion_is_not_answered():
    r=ConversationIntelligenceEngine().answer("Lịch sử Huế, không cần nói ẩm thực")
    assert r["cognition"]["topics"]==["topic:09"]
    assert r["cognition"]["excluded_topics"]==["topic:26"]
    assert "Ẩm thực:" not in r["answer"]

def test_precise_count_does_not_block_independent_cultural_facet():
    r=ConversationIntelligenceEngine().answer("Huế có bao nhiêu dân số và văn hóa có gì đặc sắc?")
    assert r["data_status"]=="PARTIAL"
    assert "Văn hóa:" in r["answer"] and "Tổng dân số" in r["answer"]

def test_origin_gap_does_not_block_known_food_overview():
    r=ConversationIntelligenceEngine().answer("Giới thiệu nguồn gốc và đặc trưng ẩm thực Ninh Bình.")
    assert r["data_status"]=="PARTIAL" and "Dê núi" in r["answer"]
    assert "Nguồn gốc ẩm thực" in r["answer"]

def test_conflicting_typed_claims_not_selected_arbitrarily(monkeypatch):
    import knowledge_cognition as m
    base={"entity_id":"dst:hue","topic_id":"topic:31/population_total","status":"VERIFIED","value":123456,"provenance":[{"source":"QA"}],"sources":["QA"],"as_of":"2025","scope":"QA"}
    monkeypatch.setattr(m,"load_typed_claims",lambda:[base,{**base,"value":234567}])
    r=ConversationIntelligenceEngine().answer("Dân số Huế năm 2025 là bao nhiêu?")
    assert r["data_status"]=="UNKNOWN" and r["cognition"]["coverage"][0]["status"]=="CONFLICT"
    assert "123.456" not in r["answer"] and "234.567" not in r["answer"]


@pytest.mark.parametrize("mode,heading", [("ON_COACH","Lời thuyết minh trên xe"),("ON_SITE","Lời thuyết minh tại điểm")])
def test_deep_narration_uses_only_reviewed_facts(monkeypatch,mode,heading):
    import knowledge_cognition as m
    claim={"entity_id":"dst:hue","topic_id":"topic:09","status":"VERIFIED","value":"Dữ kiện QA đã duyệt.","sources":["https://example.invalid/qa"],"provenance":[{"source":"QA"}],"knowledge_id":"qa:guide"}
    monkeypatch.setattr(m,"load_typed_claims",lambda:[claim,{**claim,"entity_id":"dst:other","value":"Sai đối tượng QA."}])
    entity={"entity_id":"dst:hue","name":"Huế","catalog":{"culture":"Văn bản chưa duyệt QA."}}
    plan={"action":"GUIDE_SCRIPT","guide_mode":mode,"duration_minutes":5,"topics":["topic:09","topic:18"],"scope_mode":"SHARED","jobs":[{"entity":entity,"facet":"topic:09","label":"Lịch sử","strict":False},{"entity":entity,"facet":"topic:18","label":"Văn hóa","strict":False}]}
    r=m.synthesize(plan)
    assert heading in r["answer"] and "Dữ kiện QA đã duyệt." in r["answer"]
    assert "Văn bản chưa duyệt QA." not in r["answer"] and "Sai đối tượng QA." not in r["answer"]
    assert not r["cognition"]["complete"] and r["data_status"]=="PARTIAL"
    assert "chưa phải bài thuyết minh đầy đủ 5 phút" in r["answer"]
    if mode=="ON_COACH":
        assert "Chưa xác minh thứ tự tuyến" in r["answer"]

def test_deep_narration_modes_from_plan():
    for mode,phrase in [("ON_COACH","trên xe"),("ON_SITE","tại điểm")]:
        q="Viết bài thuyết minh lịch sử Huế "+phrase
        plan=plan_query(q,recognize(q),"GUIDE_SCRIPT")
        assert plan and plan["guide_mode"]==mode


def test_guide_quality_is_not_fake_certification():
    import knowledge_cognition as m
    fact={"source":"HDVIA Verified Knowledge Warehouse","source_urls":["https://example.invalid/qa"],"value":"Dữ kiện QA đã duyệt.","event_year":None}
    sections=[{"entity_id":"qa","subject":"Địa danh QA","facet":"topic:09","label":"Lịch sử","facts":[fact,fact]}]
    lines,report=m.build_guide_narrative({"guide_mode":"ON_COACH","guide_audience":"STUDENTS","duration_minutes":5},sections)
    answer=" ".join(lines)
    assert "Các em thân mến" in answer and answer.count(fact["value"])==1
    assert report["fact_count"]==1 and report["supported_facets"]==1
    assert report["duration_fit"] is False and report["human_scores"] is None
    assert sum(report["rubric_max"].values())==100 and not report["accepted"]
    assert not report["route_verified"] and "Chưa xác minh thứ tự tuyến" in answer

def test_guide_budget_does_not_cut_verified_claim():
    import knowledge_cognition as m
    fact={"source":"HDVIA Verified Knowledge Warehouse","source_urls":["https://example.invalid/qa"],"value":" ".join(["QA"]*200),"event_year":None}
    sections=[{"entity_id":"qa","subject":"Địa danh QA","facet":"topic:09","label":"Lịch sử","facts":[fact]}]
    lines,report=m.build_guide_narrative({"duration_minutes":1},sections)
    assert report["fact_count"]==0 and report["omitted_for_duration"]==1
    assert fact["value"] not in " ".join(lines) and not report["accepted"]

def test_guide_catalog_not_counted_as_verified_coverage(monkeypatch):
    import knowledge_cognition as m
    monkeypatch.setattr(m,"load_typed_claims",lambda:[])
    entity={"entity_id":"qa","name":"QA","catalog":{"history":"Nội dung chưa duyệt."}}
    plan={"action":"GUIDE_SCRIPT","duration_minutes":5,"topics":["topic:09"],"scope_mode":"SHARED","jobs":[{"entity":entity,"facet":"topic:09","label":"Lịch sử","strict":False}]}
    r=m.synthesize(plan)
    assert r["data_status"]=="UNKNOWN" and r["cognition"]["fulfilled"]==0
    assert r["cognition"]["guide_quality"]["supported_facets"]==0
    assert not r["knowledge_evidence"] and "Nội dung chưa duyệt." not in r["answer"]


@pytest.mark.parametrize("q",["Lịch sử Huế và ẩm thực Hội An","lich su hue va am thuc hoi an","Lịch sử Hue","mật độ dân số","nguon goc ten","Văn hóa và phong tục",""])
def test_optimized_phrase_matching_preserves_original_contract(q):
    import knowledge_cognition as m
    from knowledge_recognition import normalize
    def previous(text,term):
        normal=normalize(text)
        padded=" "+normal+" "
        return " "+normalize(term)+" " in padded or (normal==normalize(text,fold=True) and " "+normalize(term,fold=True)+" " in padded)
    ctx=m._phrase_context(q)
    for _,_,keywords,_ in m.FACETS:
        for term in keywords:
            assert m._phrase_in(ctx,term)==previous(q,term)
    import knowledge_recognition as r
    exact=" "+normalize(q)+" ";folded=" "+normalize(q,fold=True)+" "
    expected=[t["id"] for t in r.taxonomy() if any(" "+normalize(k)+" " in exact or " "+normalize(k,fold=True)+" " in exact for k in t["keywords"])]
    assert r.classify_topics(q)==expected

def test_spoken_coverage_distinguishes_duration_omission():
    import knowledge_cognition as m
    def fact(value):
        return {"source":"HDVIA Verified Knowledge Warehouse","source_urls":["https://example.invalid/qa"],"value":value,"event_year":None}
    sections=[{"entity_id":"qa","subject":"QA","facet":"topic:09","label":"Lịch sử","facts":[fact("Dữ kiện QA.")]},
              {"entity_id":"qa","subject":"QA","facet":"topic:18","label":"Văn hóa","facts":[fact(" ".join(["QA"]*200))]}]
    _,report=m.build_guide_narrative({"duration_minutes":1,"guide_audience":"INTERNATIONAL"},sections)
    assert report["supported_facets"]==2 and report["spoken_facets"]==1
    assert report["coverage_ratio"]==0.5 and not report["accepted"]


@pytest.mark.parametrize("phrase,topic",[
    ("thời kỳ lịch sử, triều đại","topic:11"),
    ("sự kiện lịch sử","topic:12"),
    ("lịch sử cách mạng","topic:13"),
    ("danh nhân, nhân vật lịch sử","topic:15"),
    ("di tích, di sản lịch sử","topic:16"),
    ("di tich, di san lich su","topic:16"),
])
def test_specialized_history_does_not_expand_general_history(phrase,topic):
    from knowledge_cognition import _facets
    assert set(_facets(phrase))=={topic}
    prefix="lich su va " if phrase.isascii() else "lịch sử và "
    assert set(_facets(prefix+phrase))=={"topic:09",topic}


@pytest.mark.parametrize("question,topic,markers",[
    ("Giới thiệu lịch sử nhà Nguyễn.","topic:11",("1802","1945")),
    ("Huế trở thành kinh đô vào năm nào?","topic:09",("1802",)),
])
def test_source_probe_history_routing(question,topic,markers):
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query
    from conversation_engine import ConversationIntelligenceEngine
    plan=plan_query(question,recognize(question),"HISTORY")
    assert plan is not None
    assert plan["topics"]==[topic]
    answer=ConversationIntelligenceEngine().answer(question)
    assert all(marker in answer["answer"] for marker in markers)

def test_dynasty_specific_request_is_not_broad_history():
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query
    q="Giới thiệu kiến trúc nhà Nguyễn"
    assert plan_query(q,recognize(q),"HISTORY")["topics"]==["topic:27"]


@pytest.mark.parametrize("question,topic",[
    ("Tỉnh Lai Châu: những dữ kiện nào về văn học, thơ ca có nguồn đáng tin cậy?","topic:23"),
    ("Tỉnh Đồng Tháp: những dữ kiện nào về truyền thuyết, giai thoại, chuyện dân gian có nguồn đáng tin cậy?","topic:24"),
    ("Tỉnh Cao Bằng: những dữ kiện nào về sản phẩm và loại hình du lịch có nguồn đáng tin cậy?","topic:38"),
    ("Tỉnh Cà Mau: những dữ kiện nào về giáo dục, khoa học, công nghệ có nguồn đáng tin cậy?","topic:32"),
    ("Tỉnh Lâm Đồng: những dữ kiện nào về điểm du lịch, thắng cảnh có nguồn đáng tin cậy?","topic:36"),
    ("Thành phố Hải Phòng: những dữ kiện nào về biển, đảo, bán đảo có nguồn đáng tin cậy?","topic:06"),
])
def test_explicit_provincial_topic_never_falls_back_to_admin_summary(question,topic):
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query
    from conversation_engine import ConversationIntelligenceEngine
    p=plan_query(question,recognize(question),"ADMIN")
    assert p is not None
    assert topic in p["topics"]
    result=ConversationIntelligenceEngine().answer(question)
    assert "Vietnam Province Catalog 2025" not in result.get("sources",[])


@pytest.mark.parametrize("province",["Tỉnh Phú Thọ","Tỉnh Hưng Yên"])
@pytest.mark.parametrize("phrase,topic",[("tôn giáo, tín ngưỡng","topic:20"),("đình, đền, chùa, miếu, phủ, nhà thờ","topic:21")])
@pytest.mark.parametrize("template",["Giới thiệu {phrase} của {province}.","{province}: những dữ kiện nào về {phrase} có nguồn đáng tin cậy?"])
def test_provincial_religion_never_substitutes_generic_tourism_summary(province,phrase,topic,template):
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query
    from conversation_engine import ConversationIntelligenceEngine
    q=template.format(phrase=phrase,province=province)
    plan=plan_query(q,recognize(q),"RELIGION")
    assert plan is not None and topic in plan["topics"]
    answer=ConversationIntelligenceEngine().answer(q)
    assert "phạm vi du lịch:" not in answer["answer"]
    assert answer.get("cognition") is not None


def test_history_year_is_event_year_not_source_date():
    from knowledge_cognition import _typed_value
    job={"entity":{"entity_id":"qa:history"},"facet":"topic:09"}
    base={"entity_id":"qa:history","topic_id":"topic:09","status":"VERIFIED",
          "sources":["https://example.invalid/qa"],"provenance":[{"source":"QA"}],
          "value":"Dữ kiện QA","as_of":"2025","event_year":938}
    assert _typed_value(base,job,"938")=="Dữ kiện QA"
    assert not _typed_value(base,job,"2025")
    assert not _typed_value({**base,"event_year":None},job,"938")

def test_temporal_request_does_not_select_first_year_or_catalog(monkeypatch):
    import knowledge_cognition as m
    entity={"entity_id":"qa:history","name":"Địa danh QA","entity_type":"PROVINCE",
            "is_geographic":True,"catalog":{"history":"QA lịch sử tổng quan"}}
    rec={"entities":[entity],"purpose":"LOOKUP","mention_spans":[]}
    monkeypatch.setattr(m,"_typed_index",lambda:(frozenset(),{}))
    plan=m.plan_query("Lịch sử năm 1802 và năm 1945",rec,"HISTORY")
    assert plan and plan["time_unresolved"] and plan["year"] is None
    result=m.synthesize(plan)
    assert result["data_status"]=="UNKNOWN"
    assert "QA lịch sử tổng quan" not in result["answer"]
    assert "giai đoạn thời gian" in result["answer"]

def test_time_scope_requires_explicit_old_year_and_handles_ranges():
    from knowledge_cognition import _time_constraint
    assert _time_constraint("Lịch sử năm 938")==("938",False)
    assert _time_constraint("Lịch sử trước năm 1802")== (None,True)
    assert _time_constraint("Lịch sử từ năm 1802 đến 1945")== (None,True)
    assert _time_constraint("Văn hóa thế kỷ XIX")== (None,True)
    assert _time_constraint("Có 938 người")== (None,False)

def test_statistical_year_not_event_year():
    from knowledge_cognition import _typed_value
    job={"entity":{"entity_id":"qa:province"},"facet":"topic:31/population_total"}
    row={"entity_id":"qa:province","topic_id":"topic:31/population_total","status":"VERIFIED",
         "sources":["https://example.invalid/qa"],"provenance":[{"source":"QA"}],
         "value":123456,"scope":"QA","as_of":"2025","event_year":2024}
    assert "2025" in _typed_value(row,job,"2025")
    assert not _typed_value(row,job,"2024")
