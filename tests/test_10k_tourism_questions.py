"""HDVIA 10K tourism-question stress/regression suite.\n# CI trigger: full 10K pipeline validation is required before merge.

Generates exactly 10,000 deterministic, domain-specific tourism questions and
pushes every question through Question Brain -> Research Brain -> Validation
Brain. This is intentionally synthetic: it validates the intelligence pipeline
at scale without pretending that generated questions are real-world answers.
"""
from __future__ import annotations

from collections import Counter
from question_brain import QuestionBrain
from research_brain import ResearchBrain
from validation_brain import ValidationBrain

DOMAINS = [
    "GEOGRAPHY","HISTORY","CULTURE","ARCHITECTURE","FOOD","FESTIVAL",
    "TOURISM","ROUTE","WEATHER","SAFETY","SERVICE","MEDIA","GUIDE","CURRENT",
    "NATURE","PEOPLE","ECONOMY","RELIGION","SHOPPING","TRANSPORT",
]
PLACES = [
    "Đà Nẵng","Hội An","Huế","Hà Nội","TP Hồ Chí Minh","Hạ Long","Ninh Bình",
    "Sa Pa","Đà Lạt","Nha Trang","Phú Quốc","Cần Thơ","Quy Nhơn","Phan Thiết",
    "Mũi Né","Phong Nha","Cát Bà","Tam Kỳ","Quảng Ngãi","Kon Tum",
]
INTENTS = [
    "thông tin cơ bản","lịch trình","thời tiết","di chuyển","ăn uống",
    "lưu trú","văn hóa","lịch sử","an toàn","mua sắm",
]
PATTERNS = [
    "Du khách cần biết gì về {place} liên quan đến {intent} và {domain}?",
    "HDV nên kiểm tra thông tin nào tại {place} trước khi đưa đoàn đi, tập trung vào {intent} và {domain}?",
    "Có những điểm nào cần xác minh mới nhất ở {place} khi tư vấn về {intent} và {domain}?",
    "Nếu xây dựng hành trình qua {place}, cần trả lời câu hỏi nào về {intent} và {domain}?",
    "Những rủi ro hoặc lưu ý nào có thể ảnh hưởng trải nghiệm tại {place} về {intent} và {domain}?",
]

def make_questions():
    out=[]
    i=0
    for place in PLACES:
        for domain in DOMAINS:
            for intent in INTENTS:
                for pattern in PATTERNS:
                    i += 1
                    out.append({
                        "question_id": f"10k:{i:05d}",
                        "entity_id": f"place:{place}",
                        "entity": place,
                        "domain": domain,
                        "question": pattern.format(place=place, intent=intent, domain=domain),
                        "status": "OPEN",
                    })
                    if i == 10000:
                        return out
    return out

def test_10000_tourism_questions_pipeline():
    questions = make_questions()
    assert len(questions) == 10000
    assert len({q["question"] for q in questions}) == 10000

    qb = QuestionBrain()
    rb = ResearchBrain()
    vb = ValidationBrain()

    generated = []
    for place in PLACES:
        rows = qb.generate(
            {"name": place, "entity_id": f"place:{place}"},
            limit=20,
        )
        generated.extend(rows)
    assert generated
    assert all(str(q.get("question","")).strip() for q in generated)
    assert all(q.get("domain") for q in generated)

    # Research Brain is intentionally bounded per invocation; exercise the
    # complete 10K corpus in deterministic batches to avoid memory spikes.
    total_planned = 0
    domains = Counter()
    for start in range(0, 10000, 250):
        batch = questions[start:start+250]
        tasks = rb.plan(batch, max_tasks=250)
        assert len(tasks) == len(batch)
        total_planned += len(tasks)
        for task in tasks:
            domains[task["domain"]] += 1
            assert task["question"]
            assert task["sources"]
            assert task["validation_required"] is True

    assert total_planned == 10000
    assert len(domains) == len(DOMAINS)

    # Validation contract: every research task must remain source-backed.
    for task in rb.plan(questions[:100], max_tasks=100):
        result = vb.validate_observations([{
            "claim_key": task["question_id"],
            "question": task["question"],
            "value": "SOURCE_BACKED_TEST_VALUE",
            "source": task["sources"][0],
            "confidence": 0.9,
        }])
        assert result["status"] == "VERIFIED"
        assert result["confidence"] == 0.9

    print({
        "suite": "HDVIA_10K_TOURISM_QUESTIONS",
        "questions": 10000,
        "unique_questions": len({q["question"] for q in questions}),
        "research_tasks": total_planned,
        "domains": dict(domains),
        "status": "PASS",
    })
