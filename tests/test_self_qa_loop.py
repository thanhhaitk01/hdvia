"""Contract tests for the HDVIA self-question/self-answer loop."""
from __future__ import annotations

from self_qa_loop import SelfQALoop, evaluate_case
from test_dated_local_facets import measure, records


def test_self_qa_evaluator_accepts_clean_answer(reviewed_answer):
    result = evaluate_case(
        "Bạc Liêu ở đâu?",
        "GEOGRAPHY",
        reviewed_answer("Bạc Liêu", "topic:01", "GEOGRAPHY",
                        "Bạc Liêu nằm ở Đồng bằng sông Cửu Long, phía Tây Nam Việt Nam."),
    )
    assert result["ok"] is True
    assert result["failures"] == []


def test_self_qa_evaluator_rejects_internal_language():
    result = evaluate_case(
        "Bạc Liêu ở đâu?",
        "GEOGRAPHY",
        {"ok": True, "intent": "GEOGRAPHY",
         "answer": "Đang đối chiếu nguồn và discovery để trả lời Bạc Liêu."},
    )
    assert result["ok"] is False
    assert "internal_language" in result["failures"]


def test_self_qa_evaluator_reports_gap_and_followup():
    result = evaluate_case(
        "Nếu Huế mưa thì HDV nên đưa khách đi đâu?",
        "PLAN_B",
        {"ok": True, "intent": "PLAN_B",
         "answer": "Huế là một điểm đến nổi tiếng của Việt Nam."},
    )
    assert result["ok"] is False
    assert "topic_missing" in result["failures"]
    assert result["gap"]["primary"] == "topic_missing"
    assert result["next_questions"]


def test_self_qa_loop_can_generate_and_score_without_materializing_a_large_matrix(reviewed_answer):
    class FakeBrain:
        def generate(self, entity, **kwargs):
            return [
                {"question": "Bạc Liêu ở đâu?", "domain": "GEOGRAPHY"},
                {"question": "Huế có món gì đặc trưng?", "domain": "FOOD"},
            ]

    class FakeEngine:
        def answer(self, query):
            if "Bạc Liêu" in query:
                return reviewed_answer("Bạc Liêu", "topic:01", "GEOGRAPHY",
                                       "Bạc Liêu nằm ở Đồng bằng sông Cửu Long.")
            return reviewed_answer("Huế", "topic:26", "FOOD",
                                   "Huế nổi tiếng với bún bò Huế và nhiều món ăn đặc trưng.")

    loop = SelfQALoop(engine=FakeEngine(), brain=FakeBrain())
    report = loop.run({"name": "Đà Nẵng", "entity_id": "selfqa-test"}, limit=2, save_report=False)

    assert report["questions_generated"] == 2
    assert report["questions_evaluated"] == 2
    assert report["failed"] == 0
    assert report["pass_rate"] == 1.0
    assert report["next_action"] == "EXPAND_QUESTION_SPACE"


def test_self_qa_evaluator_rejects_answer_about_wrong_place():
    result = evaluate_case(
        "Huế có món gì đặc trưng?",
        "FOOD",
        {
            "ok": True,
            "intent": "FOOD",
            "places": [{"name": "Huế"}],
            "answer": "Đà Nẵng có nhiều món ăn miền Trung đáng thử.",
        },
    )
    assert result["ok"] is False
    assert "place_context_missing" in result["failures"]


def test_self_qa_evaluator_rejects_operational_answer_that_is_too_short():
    result = evaluate_case(
        "Đà Nẵng đi Huế bao xa?",
        "ROUTE",
        {
            "ok": True,
            "intent": "ROUTE",
            "places": [{"name": "Đà Nẵng"}, {"name": "Huế"}],
            "answer": "Khoảng 100 km.",
        },
    )
    assert result["ok"] is False
    assert "too_short" in result["failures"]


def test_religion_question_is_not_mislabeled_as_general_culture(measure):
    from question_brain import QuestionBrain
    rows = QuestionBrain().generate({"name": "Hội An"}, limit=100)
    religion = [row for row in rows if "cơ sở thờ tự và nghi lễ" in row["question"]]
    assert len(religion) == 1
    assert religion[0]["domain"] == "RELIGION"
    question = religion[0]["question"]
    partial = records(question, "RELIGION")[:1]
    partial[0]["value"] = "Hội An có chùa và nhà thờ tự dòng họ."
    assert not measure(question, "RELIGION", partial)[1]["ok"]
    # Require support for the belief, place of worship and ritual separately.
    rows = records(question, "RELIGION")
    result, verdict = measure(question, "RELIGION", rows)
    assert verdict["ok"], verdict["failures"]
    assert {item["claim_key"] for item in result["knowledge_evidence"]} == {
        "topic:20", "topic:21", "topic:20/ritual_practice"}
    for i in range(len(rows)):
        incomplete, verdict = measure(question, "RELIGION", rows[:i] + rows[i + 1:])
        assert incomplete["data_status"] == "PARTIAL" and not verdict["ok"]
    assert not evaluate_case(religion[0]["question"], "RELIGION", {"intent": "RELIGION", "answer": "Hội An chưa có đủ dữ liệu về tôn giáo."})["ok"]
    assert not evaluate_case(religion[0]["question"], "RELIGION", {"intent": "CULTURE", "answer": "Hội An có chùa."})["ok"]


def test_geography_region_expression_does_not_waive_other_checks(reviewed_answer):
    place = [{"name": "Bạc Liêu"}]
    good = reviewed_answer("Bạc Liêu", "topic:01", "GEOGRAPHY", "Bạc Liêu nằm ở Đồng bằng sông Cửu Long.")
    good["places"] = place
    assert evaluate_case("Bạc Liêu ở đâu?", "GEOGRAPHY", good)["ok"]
    for answer in ("Bạc Liêu rất đẹp.", "Huế nằm ở Bắc Trung Bộ.", "Bạc Liêu nằm ở Đồng bằng sông Cửu Long nhưng chưa có đủ dữ liệu."):
        assert not evaluate_case("Bạc Liêu ở đâu?", "GEOGRAPHY", {**good, "answer": answer})["ok"]
    assert not evaluate_case("Bạc Liêu ở đâu?", "GEOGRAPHY", {**good, "intent": "FOOD"})["ok"]


def test_evidence_layer_does_not_turn_unknown_into_pass():
    from self_qa_loop import evidence_layer, evidence_layer_summary
    assert evidence_layer("Lễ hội nào gắn với Huế?", "FESTIVAL") == "STABLE_KNOWLEDGE"
    assert evidence_layer("Lễ hội sắp tới tại Huế?", "FESTIVAL") == "DYNAMIC_OR_OPERATIONAL"
    assert evidence_layer("Ảnh đại diện Huế?", "MEDIA") == "MEDIA_REVIEW"
    row = evaluate_case("Thời tiết Huế hôm nay?", "WEATHER", {"intent": "WEATHER", "answer": "Huế: chưa có đủ dữ liệu thời tiết."})
    assert not row["ok"]
    assert evidence_layer_summary([row])["DYNAMIC_OR_OPERATIONAL"] == {"evaluated": 1, "offline_pass": 0, "offline_unresolved": 1}


def test_unknown_with_a_number_is_not_a_verified_answer():
    row = evaluate_case("Thời tiết Huế hôm nay?", "WEATHER",
        {"intent":"WEATHER", "data_status":"UNKNOWN", "places":[{"name":"Huế"}],
         "answer":"Huế: chưa có đủ dữ liệu dự báo 7 ngày."})
    assert not row["ok"]
    assert "knowledge_gap_declared" in row["failures"]

def test_reference_inscription_distinguishes_wrong_date_from_missing_evidence():
    from self_qa_loop import evaluate_inscription

    subject = "Phố cổ Hội An"
    url = "https://whc.unesco.org/en/list/948"
    correct = f"{subject} được ghi danh Di sản thế giới năm 1999."
    wrong = correct.replace("1999", "1899")
    evidence = {"subject": subject, "status": "VERIFIED", "source_urls": [url + "/"], "fact": correct}
    result = {"data_status": "VERIFIED", "answer": correct, "knowledge_evidence": [evidence]}

    assert evaluate_inscription(result, subject, "1999", url) == "PASS"
    assert evaluate_inscription({**result, "answer": wrong}, subject, "1999", url) == "FACT_MISMATCH"
    assert evaluate_inscription({**result, "answer": "Chưa có dữ liệu."}, subject, "1999", url) == "INSUFFICIENT_DATA"
    for rows in ([], [{**evidence, "subject": "Cố đô Huế"}], [{**evidence, "fact": wrong}]):
        assert evaluate_inscription({**result, "knowledge_evidence": rows}, subject, "1999", url) == "EVIDENCE_GAP"

def test_reference_inscription_checks_event_polarity_and_evidence_status():
    from self_qa_loop import evaluate_inscription

    subject = "Phố cổ Hội An"
    url = "https://whc.unesco.org/en/list/948"
    fact = f"{subject} được ghi danh Di sản thế giới năm 1999"
    evidence = {"subject": subject, "status": "VERIFIED", "source_urls": [url],
                "fact": fact, "claim_ids": ["inscription-948"], "revision": 1}
    result = {"data_status": "VERIFIED", "answer": fact, "knowledge_evidence": [evidence]}

    def grade(**updates):
        return evaluate_inscription({**result, **updates}, subject, "1999", url)

    assert grade(answer=f"{fact}, còn một ngôi nhà được xây năm 1890.") == "PASS"
    assert grade(answer=f"Năm 1999, {subject} được UNESCO ghi danh Di sản thế giới.") == "PASS"
    assert grade(answer=f"{subject} không được ghi danh Di sản thế giới năm 1999.") == "FACT_MISMATCH"
    for status in ("REVOKED", "REFERENCE"):
        assert grade(knowledge_evidence=[{**evidence, "status": status}]) == "EVIDENCE_GAP"
    assert grade(knowledge_evidence=[evidence, {**evidence, "status": "REVOKED", "revision": 2}]) == "EVIDENCE_GAP"
    assert grade(knowledge_evidence=[{**evidence, "publication_status": "AWAITING_SCOPE_REVIEW"}]) == "EVIDENCE_GAP"


def test_general_guide_faq_uses_own_catalog_not_other_destinations(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW","0")
    engine=ConversationIntelligenceEngine()
    q="Những câu hỏi du khách thường hỏi về Bà Nà Hills và cách HDV giải thích chính xác là gì?"
    result=engine.answer(q,allow_inline_research=False)
    assert result["intent"]=="GUIDE_SCRIPT"
    assert "Gợi ý hỏi đáp" in result["answer"]
    assert "Cáp treo" in result["answer"] or "cáp treo" in result["answer"]
    assert len(result["knowledge_evidence"])>=2
    assert all(e["subject"]=="Bà Nà Hills" for e in result["knowledge_evidence"])
    assert not engine._guide_faq_from_catalog("Bà Nà Hills xây dựng năm nào?", "GUIDE_SCRIPT", [], result["places"])


def test_research_tasks_are_grouped_without_publishing_answers():
    from self_qa_loop import research_tasks
    rows=[{"entity_name":"Huế","expected_domain":"HISTORY","evidence_layer":"STABLE_KNOWLEDGE","query":"Mốc lịch sử?","answer":"UNVERIFIED"}]*2
    tasks=research_tasks(rows)
    assert len(tasks)==1 and tasks[0]["failure_count"]==2
    assert tasks[0]["questions"]==["Mốc lịch sử?"]
    assert tasks[0]["status"]=="REVIEW_REQUIRED"
    assert "answer" not in tasks[0]

def test_reviewed_milestones_have_exact_entity_and_public_source():
    from knowledge_layer import exact_place_claims
    for subject in ("Hội An","Huế","Hà Nội","Hạ Long","Quảng Ngãi","Thành phố Hồ Chí Minh"):
        hits=[h for h in exact_place_claims([subject]) if h.get("claim_scope")=="HISTORICAL_MILESTONE"]
        assert hits and all(h["destination"]==subject and h["source_urls"] and h["domain"]=="HISTORY" for h in hits)
def test_upcoming_festival_requires_current_event_evidence():
    from self_qa_loop import evaluate_case

    question = "Lễ hội nào sắp tới tại Huế?"
    result = {"answer": "Chưa có đủ dữ liệu về sự kiện sắp tới tại Huế.",
              "intent": "CURRENT_EVENTS", "data_status": "UNKNOWN",
              "places": [{"name": "Huế"}]}
    assessed = evaluate_case(question, "FESTIVAL", result)
    assert not assessed["ok"]
    assert "knowledge_gap_declared" in assessed["failures"]
    assert not any(flag.startswith("intent:") for flag in assessed["failures"])
    result["intent"] = "FESTIVAL"
    assert "intent:FESTIVAL" in evaluate_case(question, "FESTIVAL", result)["failures"]
