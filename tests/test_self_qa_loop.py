"""Contract tests for the HDVIA self-question/self-answer loop."""
from __future__ import annotations

from self_qa_loop import SelfQALoop, evaluate_case


def test_self_qa_evaluator_accepts_clean_answer():
    result = evaluate_case(
        "Bạc Liêu ở đâu?",
        "GEOGRAPHY",
        {"ok": True, "intent": "GEOGRAPHY",
         "answer": "Bạc Liêu nằm ở Đồng bằng sông Cửu Long, phía Tây Nam Việt Nam."},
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


def test_self_qa_loop_can_generate_and_score_without_materializing_a_large_matrix(monkeypatch):
    class FakeBrain:
        def generate(self, entity, **kwargs):
            return [
                {"question": "Bạc Liêu ở đâu?", "domain": "GEOGRAPHY"},
                {"question": "Huế có món gì đặc trưng?", "domain": "FOOD"},
            ]

    class FakeEngine:
        def answer(self, query):
            if "Bạc Liêu" in query:
                return {"ok": True, "intent": "GEOGRAPHY",
                        "answer": "Bạc Liêu nằm ở Đồng bằng sông Cửu Long."}
            return {"ok": True, "intent": "FOOD",
                    "answer": "Huế nổi tiếng với bún bò Huế và nhiều món ăn đặc trưng."}

    loop = SelfQALoop(engine=FakeEngine(), brain=FakeBrain())
    report = loop.run({"name": "Đà Nẵng", "entity_id": "selfqa-test"}, limit=2, save_report=False)

    assert report["questions_generated"] == 2
    assert report["questions_evaluated"] == 2
    assert report["failed"] == 0
    assert report["pass_rate"] == 1.0
    assert report["next_action"] == "EXPAND_QUESTION_SPACE"
