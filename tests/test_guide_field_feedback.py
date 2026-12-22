"""Guide field feedback from the first post-launch exercise."""
import pytest
from tests.test_conversation_issue59 import chat
from journey_operations import explicit_tour_request
from chat_context import contextualize
from conversation_engine import _vehicle_access, _norm


def test_vehicle_access_is_not_poi_history(chat):
    _, user = chat
    _, post = user("vehicle")
    r = post("Đoàn 40 khách, xe 45 chỗ có thể vào tận Chùa Cầu Hội An không?")
    assert r["result"]["intent"] == "ROUTE"
    assert r["result"]["data_status"] == "UNKNOWN"
    assert "45 chỗ" in r["answer"] and "Chùa Cầu" in r["answer"]
    assert "tín ngưỡng" not in r["answer"]


def test_compact_days_and_follow_up(chat):
    _, user = chat
    _, post = user("compact")
    r = post("Ngày 1: Đà Nẵng – Hội An. Ngày 2: Hội An – Huế. Lập kế hoạch cho đoàn.")
    assert "2 ngày/chặng" in r["answer"]
    assert "Đà Nẵng → Hội An → Huế" in r["answer"]
    assert "Huế. Lập kế hoạch" not in r["answer"]
    reply = post("Nếu ngày thứ hai mưa lớn thì sao?", r["context_token"])
    assert "Ngày 2" in reply["answer"] and "giả định" in reply["answer"]


@pytest.mark.parametrize("q", ["Xe 29 chỗ đỗ ở đâu?", "Có cấm xe khách vào khu này?", "Ô tô vào được không?"])
def test_access_variants(q):
    assert _vehicle_access(_norm(q))


@pytest.mark.parametrize("q", ["Giá thuê xe 45 chỗ?", "Chùa Cầu thờ ai?", "Chỗ nào đón khách?"])
def test_other_subjects(q):
    assert not _vehicle_access(_norm(q))


def test_calendar_dates_not_tour():
    assert not explicit_tour_request("Ngày 1 tháng 5. Ngày 2 tháng 9 có ý nghĩa gì?")


def test_weekday_not_ordinal():
    q = "Ngày thứ hai tuần tới có mưa không?"
    assert contextualize(q, {"journey_id": 1}, False)[0] == q
