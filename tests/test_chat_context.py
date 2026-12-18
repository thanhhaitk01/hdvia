from chat_context import contextualize, issue_context, read_context, relevant_suggestions

HOI_AN = {"subjects": ["Hội An"], "intent": "HISTORY"}
def test_followup_history_and_script():
    q, scoped, clarification = contextualize("Nơi này hình thành từ bao giờ?", HOI_AN)
    assert "Hội An" in q and "Lịch sử" in q and not scoped and not clarification
    q, _, _ = contextualize("Viết thành bài thuyết minh 5 phút", HOI_AN)
    assert "lịch sử của Hội An" in q
    assert contextualize("Ẩm thực thì sao?", HOI_AN)[0].endswith("Hội An")

def test_new_subject_not_inherited_and_ambiguity():
    assert contextualize("Lịch sử Huế", HOI_AN, True)[0] == "Lịch sử Huế"
    assert contextualize("Chùa mới tên gì?", HOI_AN)[0] == "Chùa mới tên gì?"
    assert contextualize("Nơi này có gì?", {"subjects":["Huế","Hội An"]})[2]
    assert contextualize("Nơi này có gì?", {})[2]

def test_token_signature_account_and_session_isolation():
    token = issue_context("test-secret", 1, 2, {"places":[{"name":"Hội An"}], "intent":"HISTORY"})
    assert read_context("test-secret", token, 1, 2)["subjects"] == ["Hội An"]
    assert read_context("test-secret", token, 2, 2) == {}
    assert read_context("test-secret", token, 1, 3) == {}
    assert read_context("wrong", token, 1, 2) == {}
    assert read_context("test-secret", token + "tampered", 1, 2) == {}

def test_scoped_journey_and_no_generic_suggestions():
    ctx = {"journey_id": 5, "subjects":["Huế","Hội An"]}
    assert contextualize("Đổi ngày 2 sang Đà Nẵng", ctx, True)[1]
    assert contextualize("Ngày 2 mưa thì làm sao?", ctx)[1]
    assert relevant_suggestions({"answer":"Chưa có đủ thông tin", "places":[{"name":"Huế"}]}, "Huế") == []
    assert relevant_suggestions({"answer":"Thông tin về nhân vật", "intent":"PEOPLE"}, "Nhân vật") == []

def test_suggestions_match_answer_subject_and_available_facet():
    result = {"answer":"Hội An là thương cảng cổ.", "intent":"HISTORY", "data_status":"VERIFIED",
              "places":[{"name":"Hội An"}],
              "knowledge_evidence":[{"subject":"Hội An","claim_key":"HISTORY","fact":"Thương cảng cổ"}],
              "destination_context":[{"name":"Huế","food":"Bún bò"}]}
    assert relevant_suggestions(result, "Lịch sử Hội An") == ["Viết bài thuyết minh về lịch sử của Hội An"]


def test_departure_followup_scopes_only_active_tour():
    from datetime import date
    from journey_operations import requested_departure
    assert requested_departure("Hãy cho tôi thông tin về hành trình này nếu ngày mai xuất phát",date(2026,12,9))=="2026-12-10"
    assert requested_departure("Xuất phát ngày 26/02/2027",date(2026,12,9))=="2027-02-26"
    assert requested_departure("Ngày 2 đi đâu?",date(2026,12,9)) is None
    ctx={"journey_id":5,"subjects":["Huế","Đà Nẵng"]}
    assert contextualize("Nếu ngày mai xuất phát thì sao?",ctx)[1]
    assert not contextualize("Ngày mai xuất phát đi Hà Nội",ctx,True)[1]

def test_replan_departure_reuses_source_and_fresh_specialist():
    from datetime import date
    from chat_context import replan_departure
    source="Ngày 1: Huế\nSáng: Đại Nội.\nChiều: Chùa Thiên Mụ.\nNgày 2: Đà Nẵng\nSáng: Nghỉ ngơi."
    old={"title":"Tour","itinerary":source,"operations":{"kind":"SUPPLIED_TOUR","start_date":"2026-12-22","days":[{"day":1},{"day":2}]}}
    calls=[]
    def analyze(title,itinerary,*,start_date,quick_plan):
        calls.append((title,itinerary,start_date,quick_plan))
        return {"operations":{"kind":"SUPPLIED_TOUR","start_date":start_date,
                "days":[{"day":1,"date":start_date,"places":["Huế"]},{"day":2,"date":"2026-12-11","places":["Đà Nẵng"]}]},
                "weather_impact":[{"day":1,"forecast_dates":["2026-12-22"],"action":"OLD_FORECAST"}]},None
    result,error=replan_departure("Nếu ngày mai xuất phát thì sao?",old,analyze,today=date(2026,12,9))
    assert error is None and calls==[("Tour",source,"2026-12-10",True)]
    assert result["itinerary"]==source and "10/12/2026" in result["answer"]
    assert "OLD_FORECAST" not in result["answer"]
    assert old["operations"]["start_date"]=="2026-12-22"
    assert replan_departure("Ngày 2 đi đâu?",old,analyze,today=date(2026,12,9)) is None

def test_replan_failure_never_reuses_old_forecast():
    from datetime import date
    from chat_context import replan_departure
    old={"itinerary":"Ngày 1: Huế\nSáng: Đại Nội.\nChiều: Chùa Thiên Mụ.",
         "operations":{"kind":"SUPPLIED_TOUR","start_date":"2026-12-22","days":[{"day":1}]}}
    result,error=replan_departure("Khởi hành ngày mai",old,lambda *a,**kw:(None,"unavailable"),today=date(2026,12,9))
    assert result is None and error


def test_domain_followups_are_scoped_without_guessing_new_subjects():
    cases = [
        ("Còn lễ hội thì sao?", "Hà Giang", "PEOPLE"),
        ("Dân tộc thì sao?", "Hà Giang", "FESTIVAL"),
        ("Còn nguồn gốc thì sao?", "Bún bò Huế", "FOOD"),
        ("Cách chế biến thế nào?", "Bún bò Huế", "FOOD"),
        ("Sự nghiệp thì sao?", "Phan Bội Châu", "PEOPLE"),
        ("Di tích liên quan thì sao?", "Phan Bội Châu", "PEOPLE"),
        ("Giá vé và giờ mở cửa thì sao?", "Đại Nội Huế", "TOURISM"),
    ]
    for query, name, intent in cases:
        context = {"subjects": [name], "intent": intent}
        effective, scoped, clarification = contextualize(query, context)
        assert effective.endswith(name) and not scoped and not clarification, query
        assert contextualize(query, context, True) == (query, False, "")
    query = "Lễ hội thì sao?"
    assert contextualize(query, {"subjects": ["Huế", "Hà Giang"]})[2]
    assert contextualize(query, {}) == (query, False, "")
    assert contextualize("Lễ hội Hà Giang", HOI_AN, True)[0] == "Lễ hội Hà Giang"
    assert contextualize("Cách chế biến mì Quảng?", HOI_AN)[0] == "Cách chế biến mì Quảng?"


def test_typed_evidence_suggestions_are_subject_specific_and_verified():
    cases = [
        ("Bún bò Huế", "FOOD", "FOOD", "topic:26", "Viết bài thuyết minh về Bún bò Huế"),
        ("Phan Bội Châu", "PERSON", "PEOPLE", "topic:15", "Viết bài thuyết minh về Phan Bội Châu"),
        ("Hà Giang", "PROVINCE", "PEOPLE", "topic:31/ethnic_composition", "Viết bài thuyết minh về các dân tộc ở Hà Giang"),
        ("Hà Giang", "PROVINCE", "FESTIVAL", "topic:19", "Viết bài thuyết minh về lễ hội ở Hà Giang"),
    ]
    for name, kind, intent, key, expected in cases:
        evidence = {"subject": name, "claim_key": key, "fact": "Dữ kiện mẫu",
                    "status": "VERIFIED", "source_urls": ["https://example.invalid/reference"]}
        result = {"answer": "Thông tin đã kiểm chứng.", "intent": intent, "data_status": "VERIFIED",
                  "subjects": [{"name": name, "entity_type": kind}], "knowledge_evidence": [evidence]}
        assert expected in relevant_suggestions(result, name)
        assert expected not in relevant_suggestions(result, expected)
        for invalid in (dict(evidence, status="CANDIDATE"), dict(evidence, subject="Đối tượng khác"),
                        dict(evidence, source_urls=[])):
            assert relevant_suggestions(dict(result, knowledge_evidence=[invalid]), name) == []
        assert relevant_suggestions(dict(result, data_status="UNKNOWN"), name) == []

def test_food_followup_short_forms_resolve_current_subject():
    ctx = {"subjects":["Bún bò Huế"], "intent":"FOOD"}
    assert contextualize("Món này thường ăn kèm gì?",ctx)[0] == "Bún bò Huế thường ăn kèm gì?"
    assert contextualize("Ăn kèm thế nào?",ctx)[0].endswith("Bún bò Huế")
    assert contextualize("Cách nấu ra sao?",ctx)[0].endswith("Bún bò Huế")
    assert contextualize("Ăn kèm thế nào?",ctx,True)[0] == "Ăn kèm thế nào?"


def test_natural_elliptical_followups_keep_subject_scope():
    food = {"subjects": ["Bún bò Huế"], "intent": "FOOD"}
    for query in ("Ăn kèm gì?", "Thành phần gồm những gì?", "Nguyên liệu là gì?"):
        assert contextualize(query, food) == (query + " về Bún bò Huế", False, "")
        assert contextualize(query, food, True) == (query, False, "")
        assert contextualize(query, {}) == (query, False, "")
    for query in ("Xây dựng năm nào?", "Được xây dựng vào năm nào?", "Hình thành từ bao giờ?"):
        answer, scoped, clarification = contextualize(query, HOI_AN)
        assert answer == "Lịch sử: " + query + " về Hội An"
        assert not scoped and not clarification
    assert contextualize("Xây dựng năm nào?", {"subjects": ["Huế", "Hội An"]})[2]
    for query in ("Cách chế biến mì Quảng?", "Xây dựng năm nào ở Huế?"):
        assert contextualize(query, food) == (query, False, "")


def test_signed_guide_revision_preserves_other_dimensions_and_retrieves_fresh_scope():
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query
    from guide_structure import guide_request_profile
    query="Thuyết minh trên xe về lịch sử và văn hóa Mỹ Sơn 5 phút cho học sinh bằng tiếng Anh"
    rec=recognize(query)
    entity=rec["entities"][0]
    result={"intent":"GUIDE_SCRIPT","subjects":[entity],"answer":"PRIVATE synthetic answer",
            "cognition":{"action":"GUIDE_SCRIPT","topics":["topic:09","topic:18"],
                         "duration_minutes":5,"coverage":[{"entity_id":entity["entity_id"],"topic_id":x} for x in ("topic:09","topic:18")],
                         "guide_quality":{"mode":"ON_COACH","audience":"STUDENTS","style":"STORY","format":"SPOKEN",
                                          "delivery_request":guide_request_profile(query)}}}
    token=issue_context("secret",1,1,result)
    ctx=read_context("secret",token,1,1)
    assert "PRIVATE" not in str(ctx) and query not in str(ctx)
    edits=(
        ("Rút gọn còn 2 phút",2,"ON_COACH","STUDENTS","STORY",["en"]),
        ("Chuyển sang tại điểm",5,"ON_SITE","STUDENTS","STORY",["en"]),
        ("Viết lại cho khách lớn tuổi",5,"ON_COACH","SENIOR","STORY",["en"]),
        ("Viết lại bằng tiếng Việt",5,"ON_COACH","STUDENTS","STORY",["vi"]),
        ("Viết lại theo phong cách tương tác",5,"ON_COACH","STUDENTS","DISCOVERY",["en"]),
    )
    for message,minutes,mode,audience,style,language in edits:
        effective,scoped,clarification=contextualize(message,ctx)
        assert not scoped and not clarification,message
        plan=plan_query(effective,recognize(effective),"GUIDE_SCRIPT")
        assert plan["duration_minutes"]==minutes
        assert plan["guide_mode"]==mode and plan["guide_audience"]==audience and plan["guide_style"]==style
        assert plan["guide_delivery_request"]["output_languages"]==language
        assert {j["facet"] for j in plan["jobs"]}=={"topic:09","topic:18"}
        assert {j["entity"]["entity_id"] for j in plan["jobs"]}=={entity["entity_id"]}
    assert contextualize("Rút gọn còn 0 phút",ctx)[2]
    assert contextualize("Rút gọn còn 2 phút",{})[2]
    assert contextualize("Rút gọn còn 2 phút",ctx,True)==("Rút gọn còn 2 phút",False,"")
    assert read_context("secret",token,2,1)=={}
    assert read_context("secret",token,1,2)=={}
    result["cognition"]["requested_year"]="1900"
    narrowed=read_context("secret",issue_context("secret",1,1,result),1,1)
    assert "guide_scope" not in narrowed
    assert contextualize("Rút gọn còn 2 phút",narrowed)[2]


def test_partial_accents_follow_closed_facet_grammar():
    query = "Kiến truc và lịch su nhu the nao?"
    assert contextualize(query, HOI_AN) == (query + " về Hội An", False, "")
    for outside_scope in ("Kién truc thì sao?", "Kiến truc o Diem Moi ra sao?"):
        assert contextualize(outside_scope, HOI_AN) == (outside_scope, False, "")
