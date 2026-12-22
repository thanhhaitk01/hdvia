"""Field regressions based on a five-day tour, including counterexamples."""
import pytest
from tests.test_conversation_issue59 import chat
from journey_operations import visit_text, field_brief
from answer_focus import prepared_phrase_matcher

TOUR = """Ngày 1: TP. Hà Giang – Quản Bạ – Yên Minh – Phố cổ Đồng Văn
04:30 – 07:30: Xe giường nằm (khởi hành 21:00 tối hôm trước từ Hà Nội) đến TP. Hà Giang. Nhận xe máy (hoặc lên xe ô tô tour), ăn sáng.
08:30 – 12:00: Dừng ở Quản Bạ, đi qua rừng thông Yên Minh lãng mạn như Đà Lạt và ăn trưa tại thị trấn Yên Minh.
13:30 – 17:00: Ghé Dốc Thẩm Mã, thăm Nhà của Pao tại Sủng Là.
18:30 – 21:00: Nhận phòng tại Đồng Văn và ăn tối.
Ngày 2: Đồng Văn – Dinh Vua Mèo – Cột cờ Lũng Cú – Lô Lô Chải
08:00 – 11:30: Thăm Dinh họ Vương.
Ngày 3: Đồng Văn – Mèo Vạc
09:00 – 11:30: Đi thuyền trên sông Nho Quế.
Ngày 4: Mèo Vạc – Du Già
08:00 – 12:00: Ngắm ruộng bậc thang.
Ngày 5: Thác Du Già – Làng dệt lanh Lùng Tám – TP. Hà Giang – Hà Nội
08:00 – 10:00: Dạo bộ hoặc đi xe vào Thác Du Già.
13:00 – 19:00: Trở về Hà Nội."""


def test_five_day_field_trip(chat, monkeypatch):
    hd, user = chat
    _, post = user("hagiang")
    monkeypatch.setattr(hd.engine, "geocoder", lambda name: None)
    response = post(TOUR)
    days = response["result"]["days"]
    assert len(days) == 5
    assert days[0]["places"][:3] == ["Hà Giang", "Quản Bạ", "Yên Minh"]
    assert "Hà Nội" not in days[0]["places"] and "Hà Nội" in days[-1]["places"]
    assert "Đà Lạt" not in [x["name"] for x in response["result"]["places"]]
    assert "Ruộng bậc thang" not in days[3]["places"]
    assert response["original_itinerary"] == TOUR
    brief = response["field_brief"]
    assert len(brief) < len(response["answer"]) / 2
    assert all(x in brief for x in ("21:00", "xe máy", "ô tô", "Ngày 3", "bến", "năm nào"))
    assert "Đà Lạt" in response["answer"]


@pytest.mark.parametrize("adjective", ["đẹp", "thơ mộng", "lãng mạn", "mát mẻ", "được ví"])
@pytest.mark.parametrize("place", ["Đà Lạt", "Hà Nội", "Hội An", "Huế", "Đà Nẵng"])
def test_simile_is_not_a_visit_but_next_visit_survives(adjective, place):
    text = f"Rừng thông {adjective} như {place}. Hôm sau đến {place}."
    assert visit_text(text).count(place) == 1
    assert visit_text(text).endswith(f"Hôm sau đến {place}.")


def test_enumeration_and_actual_departure():
    text = "Tham quan các điểm như Đà Lạt, Huế. Khởi hành từ Hà Nội."
    assert visit_text(text) == text


def test_alerts_before_routine_and_incomplete_program():
    result = {"answer": "x" * 1000,
              "operations": {"kind": "SUPPLIED_TOUR", "days": [{"day":1}, {"day":2}],
                             "issues": [{"code":"TIME_OVERLAP","severity":"HIGH","day":2,"message":"Trùng giờ"}]},
              "weather_impact": [{"day":1,"official_messages":["Cảnh báo lũ"]}]}
    assert field_brief(result).index("Cảnh báo lũ") < field_brief(result).index("Trùng giờ")
    result["operations"]["issues"].append({"code":"DAY_COVERAGE_REVIEW"})
    assert field_brief(result) is None


def test_vietnamese_cues_preserve_accents():
    match = prepared_phrase_matcher("Đề nghị lap lich trinh đi Huế.")
    assert match("lập lịch trình") and match("đi Huế")
    assert not match("đi Huê") and not match("đi Huế ngay")
