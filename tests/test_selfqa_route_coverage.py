"""A route answer must address each measurement requested in the question."""
import pytest

from self_qa_loop import evaluate_case
from qa.reference_diagnostics_v2 import VERSION


def grade(question, answer, state="REFERENCE"):
    return evaluate_case(question, "ROUTE", dict(intent="ROUTE", answer=answer,
                         data_status=state, places=[dict(name="Huế"), dict(name="Đà Nẵng")]),
                         review_version=VERSION)


BOTH = "Từ Huế đến Đà Nẵng bao xa và mất bao lâu?"


@pytest.mark.parametrize("text", [
    "Huế → Đà Nẵng: khoảng cách địa lý 80 km. Chưa có dữ liệu định tuyến để xác định thời gian di chuyển.",
    "Quãng đường từ Huế đến Đà Nẵng khoảng 100 km.",
    "Huế → Đà Nẵng: 100 km, khởi hành lúc 8 giờ.",
    "Tuyến Huế đến Đà Nẵng đi 2 tiếng ở tốc độ 55 km/h.",
    "Từ Huế đến Đà Nẵng, thời gian di chuyển khoảng 2 giờ.",
    "Huế → Đà Nẵng: khoảng cách 100 km, thời gian di chuyển chưa rõ.",
])
def test_distance_and_duration_require_both(text):
    row = grade(BOTH, text, "ESTIMATE")
    assert not row["ok"]
    assert "knowledge_gap_declared" in row["failures"]


@pytest.mark.parametrize("text", [
    "Huế → Đà Nẵng: tuyến đường dài 99,5 km, khoảng 2 giờ.",
    "Huế → Đà Nẵng: khoảng cách 100km, thời gian di chuyển 120 phút.",
    "Tuyến Huế đến Đà Nẵng dài 105 km, đi khoảng hai tiếng.",
    "Tuyến Huế đến Đà Nẵng dài 105 km, mất 2h30.",
])
def test_valid_measurements_still_pass(text):
    assert grade(BOTH, text)["ok"]


def test_only_grade_what_was_requested():
    assert grade("Huế đến Đà Nẵng bao xa?", "Khoảng cách địa lý từ Huế đến Đà Nẵng là 80 km.", "ESTIMATE")["ok"]
    assert grade("Huế đến Đà Nẵng mất bao lâu?", "Thời gian di chuyển Huế đến Đà Nẵng khoảng 2 giờ.")["ok"]
    assert not grade(BOTH, "Tuyến Huế đến Đà Nẵng dài 100 km, dự tính 2 giờ.", "UNKNOWN")["ok"]


def test_default_uses_same_current_contract_as_explicit_review():
    result = dict(intent="ROUTE", answer="Tuyến Huế đến Đà Nẵng dài 100 km.", data_status="ESTIMATE")
    assert not evaluate_case(BOTH, "ROUTE", result)["ok"]
    assert not evaluate_case(BOTH, "ROUTE", result, review_version=VERSION)["ok"]
    with pytest.raises(ValueError):
        evaluate_case(BOTH, "ROUTE", result, review_version="unsupported")

def test_style_score_is_diagnostic_even_for_mixed_batch_sizes():
    from self_qa_loop import SelfQALoop

    class Engine:
        def answer(self, query):
            return dict(intent="ROUTE", answer="Tuyến Huế đến Đà Nẵng dài 100 km.", data_status="ESTIMATE")

    class Questions:
        def generate(self, entity, *, domains, limit):
            return [dict(question=BOTH if i else "Huế đến Đà Nẵng bao xa?", domain="ROUTE")
                    for i in range(limit)]

    loop = SelfQALoop(engine=Engine(), brain=Questions())
    report = loop.run_many([{"name": "Huế"}, {"name": "Đà Nẵng"}], limit=3, save_report=False)
    assert report["review_version"] == VERSION
    assert report["passed"] == 2 and report["failed"] == 1
    assert report["quality_score"] == report["pass_rate"] == round(2 / 3, 4)
    assert all(group["quality_score"] == group["pass_rate"] for group in report["entity_reports"])
    assert len({row["contract_score"] for row in report["quality_checks"]}) == 1
