"""General local field contracts: approved facts only, no test-answer lookup."""
from copy import deepcopy
import pytest
from test_site_event_detail import example_row
from test_reviewed_answer_scopes import answer_frozen
from selfqa_feedback_loop import offline

CASES = (
    ("Ở Huế, ngoài ruốc thì bánh Mẫu còn có thể ăn với gì?",
     "Ở Huế, ngoài ruốc, bánh Mẫu còn được dùng cùng rau thơm.",
     "topic:26", "FOOD", "dst:hue", "Huế"),
    ("Trong chén bánh Mẫu Huế, phần bánh và phần rắc lên trên làm từ gì?",
     "Bánh Mẫu chén ở Huế làm từ bột gạo. Người bán thường rắc đậu lên mặt bánh.",
     "topic:26", "FOOD", "dst:hue", "Huế"),
    ("Bánh cuốn Mẫu kiểu truyền thống ở Huế có nhân không?",
     "Bánh cuốn Mẫu truyền thống ở Huế là loại bánh tráng mỏng, không có nhân.",
     "topic:26", "FOOD", "dst:hue", "Huế"),
    ("Vì sao người làm hương Mẫu ở Huế lại đi hái lá rừng?",
     "Thợ làm hương ở Mẫu, Huế lấy lá A về nghiền thành bột làm chất kết dính cho que hương.",
     "topic:25", "CULTURE", "dst:hue", "Huế"),
    ("Hai thanh bắt chéo ở đầu mái nhà sàn người Mẫu ở Huế gọi là gì?",
     "Trên mái nhà sàn truyền thống của người Mẫu ở Huế, cặp thanh gỗ bắt chéo ở đầu hồi có tên là thanh A.",
     "topic:27", "DESTINATION", "dst:hue", "Huế"),
    ("Vì sao chữ trên mộc bản Mẫu ở Huế lại được khắc ngược?",
     "Mộc bản Mẫu ở Huế dùng để in sách. Chữ Hán được khắc ngược trên ván để khi in ra giấy, chữ hiện đúng chiều.",
     "topic:16", "HERITAGE", "dst:hue", "Huế"),
    ("Người trồng hoa Mẫu ở Huế đã ghép hoa hồng như thế nào?",
     "Người trồng hoa ở Mẫu, Huế đã ghép giống hồng nhập từ nước ngoài lên gốc hồng địa phương.",
     "topic:29", "PEOPLE", "dst:hue", "Huế"),
    ("Trên gốm mỹ nghệ Huế, thợ gốm kết hợp khắc hoa văn và tạo màu như thế nào?",
     "Một cách trang trí gốm Huế là khắc hoa văn lên thân gốm rồi phủ men tạo màu trước khi nung.",
     "topic:25", "CULTURE", "dst:hue", "Huế"),
    ("Đền Mẫu ở Huế thờ ai và trấn giữ hướng nào?",
     "Đền Mẫu ở Huế thờ thần A và là đền trấn phía đông của kinh thành B.",
     "topic:20", "RELIGION", "dst:hue", "Huế"),
    ("Trong kiến trúc dinh Mẫu ở Huế có những họa tiết thực vật gì?",
     "Ở dinh Mẫu tại Huế có các họa tiết nổi hình dây lá nho và cành mẫu.",
     "topic:27", "DESTINATION", "dst:hue", "Huế"),
    ("Ở Văn miếu Mẫu, Huế, màu xanh ngọc trên những mái cong đến từ vật liệu nào?",
     "Màu xanh ngọc của mái Văn miếu Mẫu ở Huế đến từ ngói lưu ly làm bằng gốm tráng men.",
     "topic:27", "DESTINATION", "dst:hue", "Huế"),
    ("Người làm bánh tráng Mẫu ở Huế phơi sương trước hay sau khi nướng?",
     "Ở Mẫu, Huế, người làm bánh tráng nướng bánh trước rồi mới đem phơi sương.",
     "topic:25", "CULTURE", "dst:hue", "Huế"),
)

@pytest.mark.parametrize("case", CASES)
def test_ranked_exact_field_assertion_and_revision(case, answer_frozen):
    claim = example_row(case)
    with offline():
        answer = answer_frozen(case[0], [claim])
    assert answer["data_status"] == "VERIFIED"
    ev, = answer["knowledge_evidence"]
    assert ev["entity_id"] == case[4] and ev["claim_key"] == case[2]
    assert ev["claim_revisions"] == [{"knowledge_id": claim["knowledge_id"], "revision": claim["revision"]}]
    assert ev["source_urls"] == claim["sources"]
    assert case[1] in answer["answer"]

@pytest.mark.parametrize("case", CASES)
def test_no_rank_can_override_wrong_scope_or_unapproved_claim(case, answer_frozen):
    row = example_row(case)
    wrong_subject = dict(row, value=row["value"].replace("Mẫu", "Khác").replace("Huế", "Nơi khác"))
    conflict = deepcopy(row)
    conflict.update(knowledge_id="qa:conflict", question=case[0], value="Một nội dung chưa xác nhận.")
    with offline():
        for rows in ([], [wrong_subject], [dict(row, publication_authorized=False)],
                     [dict(row, provenance=[])], [row, conflict]):
            answer = answer_frozen(case[0], rows)
            assert answer["data_status"] == "UNKNOWN" and not answer["knowledge_evidence"]

def test_ranked_question_paraphrase_preserves_food_slots(answer_frozen):
    row = example_row(CASES[0])
    paraphrase = "Tại Huế, ngoài ruốc thì bánh Mẫu còn được ăn cùng món gì?"
    with offline():
        assert answer_frozen(paraphrase, [row])["data_status"] == "VERIFIED"
        assert answer_frozen(paraphrase.replace("ruốc", "thịt"), [row])["data_status"] == "UNKNOWN"


def test_unindexed_building_bundle_does_not_create_an_identity(answer_frozen):
    q1 = "Dinh Mẫu ở Huế được xây dựng trong khoảng thời gian nào?"
    q2 = "Dinh Mẫu ở Huế từng được gia đình nào sử dụng và dùng vào việc gì?"
    first = "Dinh Mẫu tại Huế được xây từ năm 1901 đến năm 1904."
    second = "Gia đình A và con trai là B từng dùng dinh thự ở Huế làm nơi ở và làm việc."
    row = example_row((q1, first + " " + second, "topic:12", "HISTORY", "dst:hue", "Huế"))
    row["origin_candidate_ids"] = [10, 11]
    with offline():
        for q, text in ((q1, first), (q2, first + " " + second)):
            result = answer_frozen(q, [row])
            assert result["data_status"] == "VERIFIED"
            ev, = result["knowledge_evidence"]
            assert ev["entity_id"] == "dst:hue" and ev["fact"].startswith(text)
            assert {e["entity_id"] for e in result["subjects"]} == {"dst:hue"}
        assert answer_frozen(q2, [dict(row, origin_candidate_ids=[10])])["data_status"] == "UNKNOWN"
        assert answer_frozen(q1.replace("Dinh Mẫu", "Dinh Khác"), [row])["data_status"] == "UNKNOWN"
        assert answer_frozen(q1.replace("Huế", "Hội An"), [row])["data_status"] == "UNKNOWN"


def test_differently_worded_competing_assertion_cannot_be_hidden_by_rank(answer_frozen):
    case = next(c for c in CASES if c[0].startswith("Đền Mẫu"))
    row = example_row(case)
    conflict = dict(row, knowledge_id="qa:contradictory",
        question="Tư liệu riêng về Đền Mẫu",
        value="Đền Mẫu ở Huế thờ thần A và là đền trấn phía tây của kinh thành B.")
    with offline():
        output = answer_frozen(case[0], [row, conflict])
        assert output["data_status"] == "UNKNOWN" and not output["knowledge_evidence"]


def test_no_extra_query_field_or_unverified_site_binding(answer_frozen):
    case = next(c for c in CASES if c[0].startswith("Đền Mẫu"))
    row = example_row(case)
    with offline():
        for q in (case[0].replace("Đền Mẫu", "Đền Khác"),
                  case[0].replace("Huế", "Hội An"),
                  case[0].replace("?", " và giá vé hôm nay?")):
            output = answer_frozen(q, [row])
            assert not any(e.get("claim_revisions") == [{"knowledge_id": row["knowledge_id"],
                    "revision": row["revision"]}] for e in output.get("knowledge_evidence", []))
